"""Offline smoke regression, with synthetic inputs only. No clinical targets.

Run python -IB verify_engine.py /path/to/Reranker.gguf [--reference path/to/Reranker/runner/main.py]
with a Python 3.12 environment. A reference check requires the original Mac runtime.
"""
import argparse
import gc
import json
from pathlib import Path
import statistics
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api

# These are invented input strings for code tests, with no expected diagnoses.
SYNTHETIC = (
    "Çocukta okula gittiği günlerden beri burun akıntısı ve hapşırık mevcut.",
    "Yağlı yemeklerden sonra sağ üst kadranda ağrı ve bulantı tarifliyor.",
    "Yüzme sonrasında sağ kulakta ağrı başlamış, kulağa dokunmak ağrıyı artırıyor.",
    "Birkaç gündür ateş ve kuru öksürük var, özellikle gece terlemesi yok.",
    "Son haftalarda halsizlik ve çarpıntı. Hemoglobin düşük, ferritin de azalmış.",
    "nası desem merdiven çıkarken dizim çok ağrıyo dinlenince geçiyo.",
    "Öykü\nİki haftadır el ve ayaklarda uyuşma.\nGüç kaybı ya da yakın zamanda düşme yok.",
    "Uzağı göremiyorum. Bilhassa tahtadaki yazıları okurken zorlanıyorum.",
    "Yakını anlattı. On gündür dalgın, gün içinde sık sık uyukluyor. Ateş tariflenmedi.",
    "Önceden akşamları beliren öksürük şimdi sabah da görülüyor. Ailede alerji var.",
    "Öksürük yok, kaşıntı yok. Üç gündür iki gözde yanma ve kızarıklık artıyor.",
    "Spor sonrası sağ ayak bileği üzerine basamama, dış malleolde ağrı ve şişlik.",
)


def require(ok, message):
    if not ok:
        raise AssertionError(message)


def reject(fn, fragment):
    try:
        fn()
    except ValueError as e:
        require(fragment in str(e), "Unexpected validation message")
    else:
        raise AssertionError("Expected rejection")


def trial(path, backend, boundary=False):
    model = api.load(path, backend)
    outputs = [api.infer(model, text) for text in SYNTHETIC]
    labels = [[v["code"] for v in result["rows"]] for result in outputs]
    for q, codes, result in zip(SYNTHETIC, labels, outputs):
        require(len(codes) == len(set(codes)) == 10, "candidate count")
        require(result["tokens"] == api.token_count(model, q), "token count")
        require(all(r["title"] != r["code"] and r["title"] for r in result["rows"]), "titles")
        json.dumps(result, allow_nan=False)
    require(api.infer(model, SYNTHETIC[0])["rows"] == outputs[0]["rows"], "session drift")
    for bad in (None, "", "\r\n \t", "a\0b"):
        reject(lambda: api.infer(model, bad), "Geçerli")
    sample = "ve" + " ve"*2046
    require(api.token_count(model, sample) == 2048, "fixture length")
    reject(lambda: api.infer(model, sample+" ve"), "2049")
    if boundary:
        require(api.infer(model, sample)["tokens"] == 2048, "cutoff")
    print(model.backend, "passed", len(outputs), "queries, warm median ms",
          round(statistics.median(y["ms"] for y in outputs[1:]), 2), flush=True)
    return labels


def compare(name, a, b):
    require(len(a) == len(b) == len(SYNTHETIC), "reference size")
    print(name, "same first / top 5 set / same ten ordered",
          sum(i[0] == j[0] for i, j in zip(a, b)),
          sum(set(i[:5]) == set(j[:5]) for i, j in zip(a, b)),
          sum(i == j for i, j in zip(a, b)), flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("path", type=Path)
    p.add_argument("--reference", type=Path)
    opts = p.parse_args()
    reject(lambda: api.load(Path(__file__), "cpu"), "dosya")
    cpu = trial(opts.path, "cpu", boundary=True)
    require("mlx.core" not in sys.modules, "CPU imported Metal")
    gc.collect()
    if api._select("auto") != "mlx":
        require(not opts.reference, "reference comparison requires Apple Silicon")
        return
    native = trial(opts.path, "auto", boundary=True)
    compare("CPU vs MLX", cpu, native)
    gc.collect()
    if opts.reference:
        source = "\n".join(json.dumps(s, ensure_ascii=False) for s in SYNTHETIC) + "\n"
        proc = subprocess.run([sys.executable, "-IB", str(opts.reference), str(opts.path), "--jsonl"],
                              check=True, input=source, capture_output=True, encoding="utf-8")
        reference = [json.loads(line)["codes"] for line in proc.stdout.splitlines() if line.startswith("{")]
        compare("MLX vs original", native, reference)
        require(native == reference, "MLX ranking drift")


if __name__ == "__main__":
    main()
