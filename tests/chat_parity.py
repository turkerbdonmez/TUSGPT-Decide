"""Compare the original and distribution packaging of the same model.
Usage: python -IB tests/chat_parity.py FIRST.gguf SECOND.gguf
Both files must be in the trusted application catalog. Runs only on this device.
"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import gguf_engine as chat
from desktop import EXAMPLE


def exercise(path):
    model = chat.load(path)
    try:
        outputs = []
        for count in [None, *range(1, 11)]:
            text = EXAMPLE if count is None else f"/{count} {EXAMPLE}"
            messages = [{"role": "user", "content": text}]
            prompt = model.request("/apply-template", messages=messages)["prompt"]
            tokens = model.request("/tokenize", content=prompt, add_special=True,
                                   parse_special=True)["tokens"]
            response = model.request("/v1/chat/completions", messages=messages, temperature=0,
                                     seed=42, cache_prompt=False, stream=False, max_tokens=12)
            result, = response["choices"]
            assert result["finish_reason"] == "stop"
            assert response["usage"]["prompt_tokens"] == len(tokens)
            rows = result["message"]["content"].strip().splitlines()
            assert len(rows) == (count or 5)
            assert all(" — " in row for row in rows)
            assert len({r.partition(" — ")[0] for r in rows}) == len(rows)
            outputs.append((tokens, rows))
        for text in ["Yüzme sonrasında sağ kulak ağrısı ve akıntı gelişti.",
                     "Üç gündür aralıklı ateş ve öksürük. Başka yakınma tarif etmiyor."]:
            data = chat.infer(model, text)
            outputs.append((data["tokens"], data["rows"]))
        return outputs
    finally:
        model.close()


if __name__ == "__main__":
    assert __debug__ and len(sys.argv) == 3
    first, second = map(Path, sys.argv[1:])
    assert not first.samefile(second)
    reference = exercise(first)
    assert reference == exercise(second)
    print("PASS: default and /1 through /10 token IDs and output rows, two additional cases")
