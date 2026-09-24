"""The LLM stages of the explainer, behind one interface. LoremNarrator stands in until a real
model is wired up: deterministic lorem ipsum, seeded by what is being described."""

import hashlib
from typing import Protocol

LOREM = (
    "lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut labore "
    "et dolore magna aliqua ut enim ad minim veniam quis nostrud exercitation ullamco laboris nisi ut "
    "aliquip ex ea commodo consequat duis aute irure dolor in reprehenderit in voluptate velit esse "
    "cillum dolore eu fugiat nulla pariatur excepteur sint occaecat cupidatat non proident sunt in culpa "
    "qui officia deserunt mollit anim id est laborum"
).split()


class Narrator(Protocol):
    def summary(self, key: str, sentences: int) -> str: ...

    def question(self, key: str) -> str: ...

    def system_name(self, signature: str) -> str: ...

    def operand_name(self, key: str) -> str: ...


class LoremNarrator:
    def _words(self, key: str, count: int) -> list[str]:
        start = int(hashlib.sha256(key.encode("utf-8")).hexdigest(), 16) % len(LOREM)
        return [LOREM[(start + i) % len(LOREM)] for i in range(count)]

    def _sentence(self, key: str, count: int) -> str:
        words = self._words(key, count)
        return " ".join([words[0].capitalize()] + words[1:])

    def summary(self, key: str, sentences: int) -> str:
        return " ".join(
            f"{self._sentence(f'{key}#{i}', 9 + (i % 3) * 3)}."
            for i in range(sentences)
        )

    def question(self, key: str) -> str:
        return f"{self._sentence(key, 6)}?"

    def system_name(self, signature: str) -> str:
        return " ".join(w.capitalize() for w in self._words(signature, 2))

    def operand_name(self, key: str) -> str:
        return self._sentence(key, 4)
