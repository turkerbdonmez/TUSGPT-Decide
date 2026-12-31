"""Offline fixture tests. No remote URL or real model file is used."""
import hashlib
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import os
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import model_store as m

DATA = b"GGUF" + bytes(range(101))
URL = "https://models.invalid/model.gguf?secret=PRIVATE"
REAL_VOLUMES = m._volumes


class Reply(BytesIO):
    def __init__(self, payload=DATA, status=200, **headers):
        super().__init__(payload)
        self.status = status
        self.headers = {"Content-Length": str(len(payload)), **headers}


class ModelStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = self.enterContext(tempfile.TemporaryDirectory())
        self.base = Path(self.temp).resolve()
        self.dest = self.base / "model"
        self.target = self.dest / m.NAME
        self.enterContext(patch.dict(os.environ, {"TUSGPT_DECIDE_MODELS": str(self.dest)}, clear=True))
        self.enterContext(patch.object(Path, "home", return_value=self.base))
        self.enterContext(patch.object(m, "__file__", str(self.base / "app" / "model_store.py")))
        self.enterContext(patch.object(m, "_volumes", return_value=()))
        self.payloads = {key: DATA if key == "reranker" else DATA + bytes([i]) * i
                         for i, key in enumerate(m.MODELS)}
        fixtures = {}
        for key, edition in m.MODELS.items():
            data = self.payloads[key]
            previous = data + b"past"
            fixtures[key] = replace(edition, size=len(data), sha256=hashlib.sha256(data).hexdigest(),
                                    aliases=((len(previous), hashlib.sha256(previous).hexdigest()),))
        self.enterContext(patch.multiple(m, SIZE=len(DATA), SHA256=hashlib.sha256(DATA).hexdigest(),
                                         _BLOCK=11, MODELS=fixtures))
        self.open = self.enterContext(patch.object(m, "_open", side_effect=AssertionError("unexpected request")))
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("network blocked")))

    def body(self, data=DATA, code=200, **headers):
        self.open.side_effect = None
        self.open.return_value = Reply(data, code, **headers)

    def file(self, path, data=DATA):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_catalog(self):
        import catalog
        self.assertEqual(list(catalog.MODELS), ["reranker", "reranker_q8", "reranker_q6", "reranker_q4",
                                                "f16", "q8", "q6", "q4"])
        for family, first in (("reranker", "BF16"), ("gguf", "F16")):
            models = [m for m in catalog.MODELS.values() if m.kind == family]
            self.assertEqual([m.precision for m in models], [first, "Q8_0", "Q6_K", "Q4_K_M"])
            self.assertTrue(all(m.name.endswith(m.precision + ".gguf") for m in models))
        ids = set()
        for key, edition in catalog.MODELS.items():
            self.assertIn(catalog.COMPATIBLE[key], edition.identities)
            self.assertIn(edition.kind, ("reranker", "gguf"))
            for n, digest in edition.identities:
                self.assertGreater(n, (2 if edition.kind=="reranker" else 7) * 2**30)
                self.assertRegex(digest, r"^[a-f0-9]{64}$")
                self.assertNotIn(digest, ids)
                ids.add(digest)

    def test_all_editions(self):
        os.environ["TUSGPT_DECIDE_URL"] = "https://models.invalid/weights/{filename}"
        for key, model in m.MODELS.items():
            with self.subTest(key=key):
                data = self.payloads[key]
                self.assertEqual(m.default_url(model), "https://models.invalid/weights/" + model.name)
                self.assertEqual(m._url("org/repo", model),
                                 "https://huggingface.co/org/repo/resolve/main/" + model.name)
                self.body(data)
                saved = m.download("", model=model)
                self.open.assert_called_with(m.default_url(model), 0)
                self.assertEqual(saved, self.dest / model.name)
                self.assertEqual(saved.read_bytes(), data)
                self.assertEqual(m.detect(saved), (saved, model))
                self.assertEqual(m.verify(saved, model=model), saved)
                self.assertIn(saved, m.discover(model=model))
                previous = self.file(self.base / "old" / f"{key}.data", data + b"past")
                self.assertEqual(m.detect(previous), (previous, model))
                self.assertEqual(m.verify(previous, model=model), previous)
                self.assertEqual(next(m.candidates(previous, model)), previous)
                other = m.MODELS["reranker" if key != "reranker" else "q8"]
                with self.assertRaises(m.StoreError):
                    m.verify(saved, model=other)
        self.assertEqual(len(list(self.dest.glob("*.gguf"))), len(m.MODELS))

    def test_detect_hashes_once_for_overlapping_sizes(self):
        # Both an alias and another edition have this size. Identify by the full digest.
        path = self.file(self.base / "anything.bin", self.payloads["f16"])
        self.assertEqual(len(self.payloads["f16"]), len(DATA) + len(b"past"))
        with patch.object(hashlib, "sha256", wraps=hashlib.sha256) as digest:
            self.assertEqual(m.detect(path), (path, m.MODELS["f16"]))
            digest.assert_called_once()
        with self.assertRaises(m.StoreError):
            m.verify(path, model=m.MODELS["reranker"])
        self.file(path, b"corrupt" + DATA[3:])
        with self.assertRaises(m.StoreError):
            m.detect(path)

    def test_unapproved_edition(self):
        model = replace(m.MODELS["q8"], name="../../weights.gguf")
        with self.assertRaises(m.StoreError):
            m.download(URL, model=model)
        with self.assertRaises(m.StoreError):
            m.discover(model=model)
        self.open.assert_not_called()

    def test_multiple_resumes(self):
        for key in ("q8", "q4"):
            model = m.MODELS[key]
            self.body(self.payloads[key][:17], **{"Content-Length": str(model.size)})
            with self.assertRaises(m.StoreError):
                m.download("user/repo", model=model)
        self.assertEqual(len(list(self.dest.rglob("*.part"))), 2)
        for key in ("q4", "q8"):
            model = m.MODELS[key]
            self.body(self.payloads[key][17:], 206,
                      **{"Content-Range": f"bytes 17-{model.size - 1}/{model.size}"})
            result = m.download("user/repo", model=model)
            self.open.assert_called_with(m._url("user/repo", model), 17)
            self.assertEqual(result.read_bytes(), self.payloads[key])

    def test_external_model_directories(self):
        volumes = self.base / "Volumes"
        first = volumes / "Research" / "TUSGPT-Decide"
        second = volumes / "External Disk" / "TUSGPT-Decide"
        spec = m.MODELS["q4"]
        release = self.file(first / "Release/Models" / spec.name, self.payloads["q4"])
        local = self.file(second / "Models" / "weights.gguf", self.payloads["q4"])
        self.file(second / "Models" / "extra" / "skip.gguf", self.payloads["q4"])
        self.file(first / "unrelated" / "skip.gguf", self.payloads["q4"])
        self.file(volumes / "Private" / "Models" / "skip.gguf", self.payloads["q4"])
        with patch.object(m.sys, "platform", "darwin"), patch.object(m, "Path", side_effect=lambda p: volumes if p == "/Volumes" else Path(p)):
            items = list(REAL_VOLUMES(spec))
        self.assertEqual({path for path in items if path.exists()}, {release, local})

    def test_project_directory(self):
        folder = self.base / "TUSGPT-Decide/models"
        model = self.file(folder / "example" / "custom.gguf")
        self.file(folder / "example" / "ignored" / "deep.gguf")
        self.assertEqual(m.discover(), [model])

    def test_discover(self):
        hint = self.file(self.base / "explicit" / "renamed.bin")
        second = self.file(self.base / "explicit" / "myfile")
        os.environ["TUSGPT_DECIDE_MODEL"] = str(second)
        adjacent = self.file(self.base / "portable" / m.NAME)
        os.environ["TUSGPT_APP_ROOT"] = str(adjacent.parent)
        local = self.file(self.target)
        hf = self.base / ".cache/huggingface/hub/models--test--Decide"
        blob = self.file(hf / "blobs" / m.SHA256)
        snap = self.file(hf / "snapshots" / "version" / m.NAME)
        ollama = self.file(self.base / ".ollama/models/blobs" / ("sha256-" + m.SHA256))
        lm = self.file(self.base / ".lmstudio/models/Org/Model" / m.NAME)
        duplicate = self.file(self.base / "Downloads" / m.NAME.replace(".gguf", " (2).gguf"))
        self.file(self.base / "Downloads" / m.NAME, b"too short")
        self.file(self.base / "explicit" / "other.part")
        self.file(self.base / "Downloads" / "random.gguf")
        paths = m.discover(str(hint))
        self.assertEqual(paths[:2], [hint, second])
        self.assertEqual(set(paths), {hint, second, adjacent, local, blob, snap, ollama, lm, duplicate})
        self.assertEqual(set(m.discover(hint.parent)), set(paths))
        self.assertIn(hint, m.discover(os.fspath(hint)))
        self.open.assert_not_called()

    def test_lazy_preference(self):
        path = self.file(self.base / "selected" / "renamed.gguf")
        with patch.object(m, "model_dir", side_effect=AssertionError("unneeded directory scan")):
            self.assertEqual(next(m.candidates(path)), path)

    def test_aliases(self):
        local = self.file(self.target)
        link = self.base / "copy"
        try:
            os.link(local, link)
        except OSError:
            self.skipTest("hard links unsupported")
        self.assertEqual(m.discover(link), [link])

    def test_preexisting(self):
        self.file(self.target)
        self.assertEqual(m.download("", self.dest), self.target)
        self.open.assert_not_called()
        self.target.write_bytes(b"x" * len(DATA))
        with self.assertRaisesRegex(m.StoreError, "SHA-256"):
            m.download(URL)
        self.assertEqual(self.target.read_bytes(), b"x" * len(DATA))
        self.target.write_bytes(b"x")
        with self.assertRaises(m.StoreError):
            m.download(URL)
        self.open.assert_not_called()

    def test_default_resolves_each_canonical_repository(self):
        for edition in m.MODELS.values():
            family = "Reranker" if edition.kind == "reranker" else "GGUF"
            self.assertEqual(m.default_url(edition),
                             "https://huggingface.co/turkerberkdonmez/TUSGPT-Decide-"
                             + family + "/resolve/main/" + edition.name)
        self.open.assert_not_called()
        self.body()
        self.assertEqual(m.download(""), self.target)
        self.open.assert_called_once_with(m.MODELS["reranker"].url, 0)

    def test_opt_in(self):
        for bad in ("not a URL", "https://usr:pw@host/model", "http://models.invalid", "file:///tmp/x"):
            with self.assertRaises(m.StoreError):
                m.download(bad)
        self.open.assert_not_called()
        self.assertEqual(m._url("org/repo"), "https://huggingface.co/org/repo/resolve/main/" + m.NAME)
        self.assertEqual(m._url("https://huggingface.co/org/repo/"), m._url("org/repo"))
        self.assertEqual(m._url("https://huggingface.co/o/r/blob/main/name.gguf?download=true"),
                         "https://huggingface.co/o/r/resolve/main/name.gguf?download=true")
        self.assertEqual(m._url("https://huggingface.co/o/r/tree/main/files"),
                         "https://huggingface.co/o/r/resolve/main/files/" + m.NAME)
        self.assertEqual(m._url("https://huggingface.co/o/r/resolve/main/"),
                         "https://huggingface.co/o/r/resolve/main/" + m.NAME)
        self.assertEqual(m._url(URL), URL)
        with self.assertRaises(m.StoreError):
            m._HTTPSOnly().redirect_request(urllib.request.Request(URL), None, 302, "", {}, "http://x.invalid/unsafe")

    def test_integrity_and_progress(self):
        progress = []
        self.body()
        def tick(done, total, phase):
            self.assertFalse(self.target.exists())
            progress.append((done, total, phase))
        self.assertEqual(m.download(URL, progress=tick), self.target)
        self.assertEqual(self.target.read_bytes(), DATA)
        self.assertEqual({p[2] for p in progress}, {"İndiriliyor", "Doğrulanıyor"})
        self.assertEqual(progress[-1][:2], (len(DATA), len(DATA)))
        self.assertFalse(list(self.base.rglob("*.part")))
        self.assertEqual(m.verify(self.target), self.target)
        self.open.assert_called_once_with(URL, 0)

    def test_short_resume(self):
        self.body(DATA[:33], **{"Content-Length": str(m.SIZE)})
        with self.assertRaises(m.StoreError):
            m.download(URL)
        self.assertFalse(self.target.exists())
        part = next(self.base.rglob("*.part"))
        self.assertEqual(part.read_bytes(), DATA[:33])
        self.body(DATA[33:], 206, **{"Content-Range": f"bytes 34-{m.SIZE-1}/{m.SIZE}"})
        with self.assertRaises(m.StoreError):
            m.download(URL)
        self.assertEqual(part.read_bytes(), DATA[:33])
        self.body(DATA[33:], 206, **{"Content-Range": f"bytes 33-{m.SIZE-1}/{m.SIZE}"})
        m.download(URL)
        self.open.assert_called_with(URL, 33)
        self.assertEqual(self.target.read_bytes(), DATA)

    def test_ignored_range(self):
        self.body(DATA[:33], **{"Content-Length": str(m.SIZE)})
        with self.assertRaises(m.StoreError):
            m.download(URL)
        self.body()
        m.download(URL)
        self.open.assert_called_with(URL, 33)
        self.assertEqual(self.target.read_bytes(), DATA)

    def test_cancel_and_continue(self):
        event = threading.Event()
        event.set()
        with self.assertRaises(m.Cancelled):
            m.download(URL, cancel=event)
        self.open.assert_not_called()
        event.clear()
        self.body()
        def tick(n, total, phase):
            if phase == "Doğrulanıyor":
                event.set()
        with self.assertRaises(m.Cancelled):
            m.download(URL, progress=tick, cancel=event)
        self.assertFalse(self.target.exists())
        self.assertEqual(next(self.base.rglob("*.part")).read_bytes(), DATA)
        self.assertEqual(m.download(URL), self.target)
        self.open.assert_called_once()

    def test_hash_and_lengths(self):
        for data in (b"x"*m.SIZE, DATA+b"x", DATA[:-1]):
            self.body(data)
            with self.assertRaises(m.StoreError):
                m.download(URL)
            self.assertFalse(self.target.exists())
        self.body()
        self.assertEqual(m.download(URL), self.target)
        self.assertEqual(self.target.read_bytes(), DATA)

    def test_no_link_overwrite(self):
        original = self.file(self.base/"original")
        path = self.dest / (".tusgpt-decide-" + m.SHA256[:16]) / "weights.part"
        path.parent.mkdir(parents=True)
        try:
            path.symlink_to(original)
        except OSError:
            self.skipTest("symlinks unavailable")
        with self.assertRaises(m.StoreError):
            m.download(URL)
        self.open.assert_not_called()
        self.assertEqual(original.read_bytes(), DATA)

    def test_target_conflict(self):
        self.body()
        def tick(done, total, phase):
            if done == total and phase == "Doğrulanıyor":
                self.target.write_bytes(b"keep")
        with self.assertRaises(m.StoreError):
            m.download(URL, progress=tick)
        self.assertEqual(self.target.read_bytes(), b"keep")

    @unittest.skipUnless(sys.platform.startswith("linux") or sys.platform == "darwin", "POSIX")
    def test_removable_fs_rename(self):
        self.body()
        with patch("os.link", side_effect=OSError("unsupported")):
            self.assertEqual(m.download(URL), self.target)
            self.assertEqual(self.target.read_bytes(), DATA)
            part = self.file(self.base / "other", b"unexpected")
            with self.assertRaises(FileExistsError):
                m._publish(part, self.target)
        self.assertEqual(part.read_bytes(), b"unexpected")
        self.assertEqual(self.target.read_bytes(), DATA)

    def test_exclusive_lock(self):
        self.body()
        calls = []
        def tick(done, total, phase):
            if not calls:
                calls.append(phase)
                with self.assertRaises(m.StoreError):
                    m.download(URL)
        self.assertEqual(m.download(URL, progress=tick), self.target)
        self.assertEqual(self.target.read_bytes(), DATA)
        self.open.assert_called_once()

    def test_no_url_in_errors(self):
        for ex in [urllib.error.URLError(URL), urllib.error.HTTPError(URL, 404, URL, {}, None)]:
            self.open.side_effect = ex
            with self.assertRaises(m.StoreError) as e:
                m.download(URL)
            self.assertNotIn("PRIVATE", str(e.exception))

    def test_space(self):
        with patch("shutil.disk_usage") as usage:
            usage.return_value.free = 0
            with self.assertRaises(m.StoreError):
                m.download(URL)
        self.open.assert_not_called()


if __name__ == "__main__":
    unittest.main()
