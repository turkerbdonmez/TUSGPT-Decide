"""Offline TUSGPT-Decide Reranker inference. Built with Bilge.

Workers load one verified model and reuse it. The public result is JSON-safe.
No query logs, external calls, auxiliary model files or training data.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import platform
import sys
import time

import gguf
import numpy as np
from scipy.sparse import csr_matrix

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from catalog import MODELS, RERANKER_MAX_TOKENS as MAX_TOKENS
import atlas, ca_math, ca_tokens, metric_head, clinical, encoder
from rank_ops import bind, mx
from titles_tr import TITLES
import rank_concord as rank

# Preserve the original first-stage ordering before reranking.
STAGE = "fusion"
TOK = "14c464852f93d493f7a0814a28c62f3fecedfcc987ee2e6a3714266fb72cff88"


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


class Dictionary:
    """BLAKE2b lookup in original CSR row order without the clear-text vocabulary."""
    def __init__(self, arr):
        self.ids = {r.tobytes(): i for i, r in enumerate(arr)}
        check(len(self.ids) == len(arr), "Vocabulary index collision")

    def __len__(self):
        return len(self.ids)

    def get(self, text, default):
        key = hashlib.blake2b(text.encode(), digest_size=16).digest()
        return self.ids.get(key, default)


def lexical(t):
    m = dict(n=15799, keys=t['keys'], idf=t['idf'])
    for k in ('vocab', 'grams'):
        m[k] = Dictionary(t[k])
    for k in ('words', 'pairs', 'chars', 'terms'):
        vals = t[k+'.val'].astype('f')
        cols = t[k+'.cols'].astype('i4')
        ptr = t[k+'.ptr']
        x = csr_matrix((vals, cols, ptr), shape=(len(ptr)-1, m['n']))
        x.check_format(full_check=True)
        m[k] = x
    return m


def _win_peak_gib():
    # PROCESS_MEMORY_COUNTERS as documented by the Windows SDK. Use the
    # process pseudo-handle, which must not be closed.
    import ctypes as c
    from ctypes import wintypes as w

    class Counters(c.Structure):
        _fields_ = [("cb", w.DWORD), ("PageFaultCount", w.DWORD)] + [
            (name, c.c_size_t) for name in (
                "PeakWorkingSetSize", "WorkingSetSize",
                "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
                "PagefileUsage", "PeakPagefileUsage",
            )
        ]

    kernel = c.WinDLL("kernel32")
    current = kernel.GetCurrentProcess
    current.argtypes = []
    current.restype = w.HANDLE
    counters = Counters()
    counters.cb = c.sizeof(Counters)
    get_info = kernel.K32GetProcessMemoryInfo
    get_info.argtypes = [w.HANDLE, c.POINTER(Counters), w.DWORD]
    get_info.restype = w.BOOL
    if get_info(current(), c.byref(counters), counters.cb):
        return counters.PeakWorkingSetSize / 2**30
    return None


def _peak_gib():
    try:
        if sys.platform == "win32":
            return _win_peak_gib()
        import resource
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak / (2**30 if sys.platform == "darwin" else 2**20)
    except (ImportError, AttributeError, OSError):
        return None


def _select(backend):
    if backend == "cpu":
        backend = "numpy"
    if backend not in ("auto", "numpy", "mlx"):
        raise ValueError("Desteklenmeyen hesaplama seçeneği.")
    apple = sys.platform == "darwin" and platform.machine().lower() == "arm64"
    if not apple and backend == "mlx":
        raise ValueError("Metal için Apple Silicon gerekir.")
    if not apple or backend == "numpy":
        return "numpy"
    try:
        ops = encoder._backend(backend)
    except (OSError, ImportError, RuntimeError):
        if backend == "mlx":
            raise RuntimeError("Metal başlatılamadı. CPU seçeneğini deneyin.") from None
        return "numpy"
    return "numpy" if ops is np else "mlx"


def _match(size, digest, expected_key=None):
    candidates = [
        key for key, spec in MODELS.items()
        if spec.kind == "reranker" and (expected_key is None or expected_key == key)
        and (size, digest) in spec.identities
    ]
    check(len(candidates) == 1, "Bu dosya seçili Reranker sürümüyle eşleşmiyor.")
    return candidates[0]


def _encoder_weight(tensor, precision):
    q = gguf.GGMLQuantizationType
    if precision == "BF16":
        check(tensor.tensor_type == q.BF16, "Expected BF16 Reranker weights")
        return tensor.data.view("<u2")
    if len(tensor.shape) == 1:
        check(tensor.tensor_type == q.F32, "Expected FP32 normalization weights")
        return tensor.data
    kinds = {"Q8_0": (q.Q8_0,), "Q6_K": (q.Q6_K,), "Q4_K_M": (q.Q4_K, q.Q6_K)}
    check(tensor.tensor_type in kinds.get(precision, ()), "Reranker precision mismatch")
    return encoder.PackedMatrix(tensor)


class _Model:
    def __init__(self, path, backend, expected_key=None):
        # Validate the full pinned artifact before reading its tensor metadata,
        # constructing the tokenizer or loading LightGBM text models.
        path = Path(path)
        check(path.is_file(), "Belirtilen Reranker dosyası bulunamadı.")

        def fingerprint():
            s = path.stat()
            return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns

        before = fingerprint()
        with path.open("rb") as f:
            self.sha = hashlib.file_digest(f, "sha256").hexdigest()
        self.key = _match(before[2], self.sha, expected_key)
        self.precision = MODELS[self.key].precision
        check(fingerprint() == before, "Yükleme sırasında dosya değişti.")
        self.container = r = gguf.GGUFReader(path)
        check(fingerprint() == before, "Yükleme sırasında dosya değişti.")
        # The byte size and full SHA-256 have already matched a registered file.
        # Only the pinned legacy exports may use a different stage label.
        declared_stage = r.get_field("decide.stage").contents()
        legacy = (before[2], self.sha) in MODELS[self.key].aliases
        self.stage = "reranker"
        check(r.get_field("general.architecture").contents() == "tusgpt-decide-bidir" and
              r.get_field("decide.format").contents() == "decide-portable-1" and
              (declared_stage == self.stage or (legacy and bool(declared_stage))), "Model mimarisi Reranker ile uyumsuz.")
        declared = r.get_field("decide.precision")
        check((declared.contents() if declared is not None else "BF16") == self.precision,
              "Reranker dosyasının hassasiyeti farklı.")
        tables = {'encoder': {}, 'lex': {}, 'decide': {}, 'port': {}}
        for t in r.tensors:
            namespace, key = t.name.split('.', 1)
            data = t.data
            if namespace == 'encoder':
                data = _encoder_weight(t, self.precision)
            tables[namespace][key] = data
        a = tables['decide']
        tok = a['tokenizer'].tobytes()
        check(hashlib.sha256(tok).hexdigest() == TOK == r.get_field('decide.tokenizer_sha256').contents(),
              'Bilge tokenizer does not match')
        self.labels = json.loads(a['labels'].tobytes())
        check({r["code"] for r in self.labels if r["visible"]} == TITLES.keys(),
              "Başlık listesi Reranker kodlarıyla uyumsuz.")
        self.encoder = encoder.Encoder(json.loads(a['config'].tobytes()), tables['encoder'], backend)
        self.tokenize = encoder.Tokens(tok.decode('utf-8'))
        self.backend = self.encoder.backend
        self.ranker = rank.Ranker(self.labels, a, lexical(tables['lex']), STAGE)
        check(len(self.ranker.scope.ids) == 10317, 'Unexpected cohort')
        if self.encoder.backend == 'mlx':
            self.encoder.xp.set_cache_limit(2 * 2**30)

        with bind(self.encoder.xp):
            port = tables['port']

            def take(prefix):
                return {k[len(prefix):]: v for k, v in port.items() if k.startswith(prefix)}

            self.atlas = atlas.Atlas(take('a.'))
            self.head = metric_head.Projection(take('ct.'), self.atlas.g)
            self.strength = float(port['ct.weight'][0])
            rules = [name for name in port if name.endswith('.rule')]
            check(len(rules)==1, "Sıralama ağırlıkları doğrulanamadı.")
            policy = {self.stage: port[rules[0]].tolist()}
            self.clinical = clinical.Clinical(
                self.head, take(rules[0][:-4]), dict(take('lx.'), vis=self.head.vis), policy
            )
            check(np.array_equal(self.head.vis, self.atlas.vis), 'Projection visibility error')
            check(abs(self.strength - .14) < 1e-7, 'Invalid projection coefficient')
            self.projection = port['projection']
            check(np.array_equal(self.atlas.vis, np.sort(self.ranker.scope.ids)), 'Scope drift')
            self.bank = mx.array(self.atlas.a['bank'])
            self.nets = [
                {k: mx.array(v) for k, v in take(f'm{i}.').items()}
                for i in range(4)
            ]
            mx.eval(self.nets, self.bank)

    def _rank(self, tx, scope=None):
        v, q, n = ca_tokens.query(self, tx[0], self.projection)
        initial = self.ranker.predict(v, tx)[STAGE]
        ids, x = self.atlas.search(v, q, atlas.words(tx))
        z, _ = ca_math.infer('combined', self.nets, None, self.bank, q, ids, x)
        merged = ca_math.merge(initial, ids, z, self.atlas.g)
        pool = clinical.wide(self.atlas, v, tx, q, initial)
        out = self.clinical.predict(v, tx, merged, pool)[self.stage]
        check(len(set(self.atlas.g[out[0]])) == 10 and np.isin(out, self.atlas.vis).all(),
              'Invalid ranking')
        if scope is not None:
            full, _, _ = self.atlas.search(v, q, atlas.words(tx), visible=False)
            scope.extend(self.labels[i]["code"] for i in full[0])
        return out[0].tolist(), n


def load(path, backend="auto", expected_key=None):
    """Load a pinned GGUF. Backend can be auto, mlx, numpy or the cpu alias."""
    selected = _select(backend)
    try:
        return _Model(path, selected, expected_key)
    except (ImportError, OSError, MemoryError, RuntimeError):
        if backend != "auto" or selected != "mlx":
            raise
    # Release any partly constructed GPU model before retrying on CPU.
    return _Model(path, "numpy", expected_key)


def _clean(text):
    try:
        return encoder.clean(text)
    except (TypeError, ValueError):
        raise ValueError("Geçerli bir olgu metni girin.") from None


def token_count(model, text):
    """Count the actual untruncated input including BOS, even above the limit."""
    text = _clean(text)
    return len(model.tokenize.tokenizer.encode(text, add_special_tokens=True).ids)


def infer(model, text, include_catalog=False):
    """Return ten ordered Reranker candidates. Display only the desired prefix."""
    start = time.perf_counter()
    text = _clean(text)
    scope = [] if include_catalog else None
    with bind(model.encoder.xp):
        order, n = model._rank([text],scope)
    rows = []
    for i in order:
        label = model.labels[i]
        check(label["visible"], "Görünür olmayan ICD kodu.")
        rows.append({"code": label["code"], "title": TITLES[label["code"]]})
    check(len(rows) == len({r["code"] for r in rows}) == 10, "Eksik sıralama.")
    return {**({"atlas":scope} if include_catalog else {}), "rows": rows, "tokens": int(n), "ms": 1000.0 * (time.perf_counter() - start),
            "backend": model.backend, "peak_gib": _peak_gib()}
