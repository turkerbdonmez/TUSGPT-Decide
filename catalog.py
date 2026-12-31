"""The model editions accepted by TUSGPT-Decide. Only pinned file identities are accepted."""
from __future__ import annotations

from dataclasses import dataclass


# Includes BOS. Earlier Reranker headers recorded a smaller application limit.
RERANKER_MAX_TOKENS = 2048


@dataclass(frozen=True, slots=True)
class Model:
    key: str
    label: str
    name: str
    size: int
    sha256: str
    kind: str
    aliases: tuple[tuple[int, str], ...] = ()

    @property
    def limit(self) -> int:
        return 8192 if self.kind == "gguf" else RERANKER_MAX_TOKENS

    @property
    def repo_id(self) -> str:
        repo = "TUSGPT-Decide-GGUF" if self.kind == "gguf" else "TUSGPT-Decide-Reranker"
        return "turkerberkdonmez/" + repo

    @property
    def url(self) -> str:
        return f"https://huggingface.co/{self.repo_id}/resolve/main/{self.name}"

    @property
    def precision(self) -> str:
        return self.label.split(" · ")[-1]

    @property
    def disk(self) -> str:
        return f"{self.size / 1e9:.2f} GB".replace(".", ",")

    @property
    def ram(self) -> str:
        return f"{CPU_PEAK_GIB[self.key]:.2f} GiB".replace(".", ",")

    @property
    def identities(self) -> tuple[tuple[int, str], ...]:
        return ((self.size, self.sha256), *self.aliases)


# A second approved packaging of identical weights may have different metadata.
COMPATIBLE = {
    "reranker_q8": (3532964672, "f23ba96dc9262a506781005f2c701e74da7ca8b6d5bfa8ae33c06ec9f6ef7931"),
    "reranker_q6": (3225873216, "5db17bb68bc8884a9650c980fe58f7af3a957d3d5b7e2639f0ac9e4294ba33c1"),
    "reranker_q4": (2935735104, "1f62dd287e4a59c709f40044138893ef9fb9252986817b2136038436343e3325"),
    "reranker": (4721537632, "e1b8669334641bf69743ceee3deb7f432a64eff8e2750be6a84d01e368419cc3"),
    "q8": (10466619936, "f9358a69b6cb6ff01fbe0d8cc8da57010a9faa4a10fd0baa1a2864ad1e23e01e"),
    "q4": (8344175136, "719e1c0e6aaf95fa100efa859470b35abee7bf4cb18d3cb72e1df9bc2ddd1aae"),
    "f16": (14705979872, "d1795252e049de64011f89ad2ce94c78c8a6aefbc7c393e7e0e677e0c54245f9"),
    "q6": (9371451936, "1808f1d08d5d281ba8ba01ee2065db61053c80fd7ace648136898087a72115d1"),
}

PUBLIC = {
    "reranker_q8": (3532964672, "34256c43ae7a93c7e2c784583c22e450b69735f0e759df0475e038ac85c90eb2"),
    "reranker_q6": (3225873216, "d2e4a1dfa5e475f3997f2b4a8623f4a313b88d7ce771eeaa8ff67acbd4c7996d"),
    "reranker_q4": (2935735104, "48adc0fc0193ae958239cd504fda74b6533cbb8887fa662922554b19dce8c6f6"),
    "reranker": (4721537632, "aabba2042ea88f1e60e700f42dde2484aee129e5ef57b1ecc38f0d055b90b4b1"),
    "q8": (10466619904, "19a862fbd08bbef61e35c9a08db7a0a2f1d21f16b46e0580010ea5759407166a"),
    "f16": (14705979872, "ca5780729a451253e24069b84ab12a7cfa4bb05ced4efbd6edddc709316b9b76"),
    "q6": (9371451904, "a531b7ce3d88a621f111bf36f496fb9c7b7def1e32c6bf09b6db814f81e48e0f"),
    "q4": (8344175104, "139bcf9ea271ce3299d4b68f308c34902594a1f6f324b80d6cf5b4d0824bd59d"),
}


def _entry(key: str, precision: str) -> Model:
    source = COMPATIBLE[key]
    size, digest = PUBLIC.get(key, source)
    aliases = (source,) if source != (size, digest) else ()
    reranker = key.startswith("reranker")
    kind = "reranker" if reranker else "gguf"
    label = ("Reranker" if reranker else "GGUF") + " · " + precision
    name = "TUSGPT-Decide-" + ("Reranker-" if reranker else "") + precision + ".gguf"
    return Model(key, label, name, size, digest, kind, aliases)


MODELS = {
    key: _entry(key, precision)
    for key, precision in (
        ("reranker", "BF16"),
        ("reranker_q8", "Q8_0"),
        ("reranker_q6", "Q6_K"),
        ("reranker_q4", "Q4_K_M"),
        ("f16", "F16"),
        ("q8", "Q8_0"),
        ("q6", "Q6_K"),
        ("q4", "Q4_K_M"),
    )
}


# Mean of three independent peak RSS samples, short synthetic cases (macOS arm64,
# CPU). This is process memory, not a minimum for the whole operating system.
CPU_PEAK_GIB = {
    "reranker": 4.62, "reranker_q8": 3.78, "reranker_q6": 3.55, "reranker_q4": 3.36,
    "f16": 19.08, "q8": 15.13, "q6": 14.11, "q4": 13.15,
}
