"""Optional local smoke utility. Desktop workers import api directly."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import api


def main():
    parser = argparse.ArgumentParser(description="TUSGPT-Decide Reranker · Built with Bilge")
    parser.add_argument("file", type=Path)
    parser.add_argument("--backend", choices=["auto", "mlx", "numpy", "cpu"], default="auto")
    parser.add_argument("--top", type=int, choices=range(1, 11), default=5)
    args = parser.parse_args()
    print("Araştırma sürümü. Kişisel bilgi girmeyin. Her satır ayrı bir olgudur.")
    model = api.load(args.file, args.backend)
    for line in sys.stdin:
        if line.strip() == "/q":
            break
        try:
            result = api.infer(model, line)
        except ValueError as ex:
            print(ex, flush=True)
            continue
        for i, row in enumerate(result["rows"][:args.top], 1):
            print(f"{i}. {row['code']} — {row['title']}")
        print(f"{result['backend']} · {result['tokens']} token · {result['ms']:.1f} ms", flush=True)


if __name__ == "__main__":
    main()
