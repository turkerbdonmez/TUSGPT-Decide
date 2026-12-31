"""Build the optional lexical index directly from pinned model arrays and an ICD catalog.

Usage: python -IB tools/build_scope.py path/to/Reranker.gguf path/to/evaluation-labels.json
Reads only the approved tensor file and the label table. No engine or training inputs.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path

import gguf
import numpy as np
from scipy.sparse import csc_matrix, csr_matrix

MODEL_SHA = "aabba2042ea88f1e60e700f42dde2484aee129e5ef57b1ecc38f0d055b90b4b1"
LABEL_SHA = "aa180bcca1a721b9facd3d5dc7bd53b761413bfa05ca1bab3ba9c84586cfb655"
SHAPE = (262144, 15799)
TOP = 320
OUTPUT = Path(__file__).resolve().parents[1] / "assets" / "scope.npz"


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def source(model, labels):
    before = model.stat()
    with model.open("rb") as stream:
        check(hashlib.file_digest(stream, "sha256").hexdigest() == MODEL_SHA, "Reranker identity")
    raw = labels.read_bytes()
    check(hashlib.sha256(raw).hexdigest() == LABEL_SHA, "ICD catalog identity")
    keys = ("code", "title", "task", "visible")
    table = [{key: item[key] for key in keys} for item in json.loads(raw)]
    check(len({r["code"] for r in table}) == len(table) == SHAPE[1], "ICD count")
    # Read-only memory map. No neural layers or execution backend are instantiated.
    reader = gguf.GGUFReader(model, "r")
    wanted = {"decide.labels", "port.a.val", "port.a.col", "port.a.ptr", "port.a.vis"}
    parts = {t.name: t.data for t in reader.tensors if t.name in wanted}
    check(parts.keys() == wanted, "missing tensors")
    stored = json.loads(parts["decide.labels"].tobytes())
    for item, prior in zip(table, stored, strict=True):
        check(all(item[k] == prior[k] for k in ("code", "task", "visible")), "ICD column order")
        check(item["title"].strip() and isinstance(item["visible"], bool), "invalid label")
    visible = [i for i, item in enumerate(table) if item["visible"]]
    check(len(visible) == 10317 and np.array_equal(visible, parts["port.a.vis"]), "ICD visibility")
    values, columns, pointers = (parts["port.a." + name] for name in ("val", "col", "ptr"))
    check(values.dtype == np.float32 and columns.dtype == pointers.dtype == np.int32, "unexpected types")
    check(pointers[-1] == len(values) == len(columns), "profile size")
    features = csr_matrix((values, columns, pointers), shape=SHAPE, copy=False)
    features.check_format(full_check=True)
    check(np.isfinite(values).all(), "non-finite weights")
    by_class = features.tocsc()
    by_class.sort_indices()
    check(by_class.has_canonical_format, "duplicate feature IDs in a class")
    after = model.stat()
    check((before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) ==
          (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns), "Reranker changed")
    return table, by_class


def compress(profiles):
    """Keep high positive weights, break ties by smaller feature ID, do not rescale."""
    capacity = SHAPE[1] * TOP
    values = np.empty(capacity, dtype=np.float32)
    features = np.empty(capacity, dtype=np.int32)
    pointers = np.zeros(SHAPE[1] + 1, dtype=np.int32)
    end = 0
    for j, (a, b) in enumerate(zip(profiles.indptr[:-1], profiles.indptr[1:])):
        x = profiles.data[a:b]
        positives = np.flatnonzero(x > 0)
        check(len(positives), f"no positive feature in column {j}")
        keep = positives[np.argsort(-x[positives], kind="stable")[:TOP]]
        keep.sort()
        start, end = end, end + len(keep)
        values[start:end] = x[keep]
        features[start:end] = profiles.indices[a:b][keep]
        pointers[j + 1] = end
    thin = csc_matrix((values[:end], features[:end], pointers), shape=SHAPE, copy=False).tocsr()
    thin.check_format(full_check=True)
    check(thin.has_canonical_format and thin.nnz == end, "CSR conversion")
    ptr = thin.indptr.astype("<i4", copy=False)
    col = thin.indices.astype("<u2")
    val = thin.data.astype("<f2")
    check(np.array_equal(col, thin.indices), "column overflow")
    check(np.all(val > 0) and np.isfinite(val).all(), "float16 over/underflow")
    check(np.array_equal(np.bincount(col, minlength=SHAPE[1]), np.diff(pointers)), "column counts")
    return ptr, col, val


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("labels", type=Path)
    argv = parser.parse_args()
    data, profiles = source(argv.model, argv.labels)
    ptr, col, val = compress(profiles)
    blob = json.dumps(data, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    output = io.BytesIO()
    np.savez_compressed(output, ptr=ptr, col=col, val=val, labels=np.frombuffer(blob, dtype=np.uint8))
    payload = output.getvalue()
    with np.load(io.BytesIO(payload), allow_pickle=False) as checkfile:
        for key, array in (("ptr", ptr), ("col", col), ("val", val)):
            check(np.array_equal(checkfile[key], array), f"{key} serialization")
        check(json.loads(checkfile["labels"].tobytes()) == data, "label serialization")
    if OUTPUT.exists():
        check(OUTPUT.read_bytes() == payload, "Different index already exists")
    else:
        OUTPUT.parent.mkdir(exist_ok=True)
        with OUTPUT.open("xb") as out:
            out.write(payload)
    print(json.dumps(dict(shape=SHAPE, source_nnz=profiles.nnz, nnz=len(col), labels=len(data),
                          min_weight=float(val.min()), max_weight=float(val.max()), bytes=len(payload),
                          sha256=hashlib.sha256(payload).hexdigest())))


if __name__ == "__main__":
    main()
