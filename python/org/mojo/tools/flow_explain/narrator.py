"""The LLM stages of the explainer, behind one interface. LoremNarrator stands in until a real
model is wired up: deterministic lorem ipsum, seeded by what is being described."""

import hashlib
from typing import Protocol, TypedDict

LOREM = (
    "lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut labore "
    "et dolore magna aliqua ut enim ad minim veniam quis nostrud exercitation ullamco laboris nisi ut "
    "aliquip ex ea commodo consequat duis aute irure dolor in reprehenderit in voluptate velit esse "
    "cillum dolore eu fugiat nulla pariatur excepteur sint occaecat cupidatat non proident sunt in culpa "
    "qui officia deserunt mollit anim id est laborum"
).split()


class NarrationStatus(TypedDict):
    source: str
    narrated: int
    missing: int
    stale: int


class Narrator(Protocol):
    """Every method takes the text to show when no narration is available."""

    def region_summary(self, region_id: str, fallback: str) -> str: ...

    def chapter_summary(self, signature: str, fallback: str) -> str: ...

    def question(self, region_id: str, fallback: str) -> str: ...

    def answer_name(self, region_id: str, arm: int, fallback: str) -> str: ...

    def operand_names(self, node_id: str, fallback: list[str]) -> list[str]: ...

    def system_name(self, signature: str, fallback: str) -> str: ...

    def outcome_name(self, region_id: str, fallback: str) -> str: ...

    def failure_label(self, region_id: str, catch_node: str, fallback: str) -> str: ...

    def lane_name(self, package: str, fallback: str) -> str: ...

    def status(self) -> NarrationStatus: ...


class LoremNarrator:
    """Lorem ipsum for the generated texts; the fixed labels (answers, outcomes, failures, lanes) keep
    their fallback so the page stays readable."""

    def words(self, key: str, count: int) -> list[str]:
        start = int(hashlib.sha256(key.encode("utf-8")).hexdigest(), 16) % len(LOREM)
        return [LOREM[(start + i) % len(LOREM)] for i in range(count)]

    def sentence(self, key: str, count: int) -> str:
        words = self.words(key, count)
        return " ".join([words[0].capitalize()] + words[1:])

    def summary(self, key: str, sentences: int) -> str:
        return " ".join(
            f"{self.sentence(f'{key}#{i}', 9 + (i % 3) * 3)}." for i in range(sentences)
        )

    def region_summary(self, region_id: str, fallback: str) -> str:
        return self.summary(region_id, 2 if region_id.startswith("decision:") else 1)

    def chapter_summary(self, signature: str, fallback: str) -> str:
        return self.summary(signature, 2)

    def question(self, region_id: str, fallback: str) -> str:
        return f"{self.sentence(region_id, 6)}?"

    def answer_name(self, region_id: str, arm: int, fallback: str) -> str:
        return fallback

    def operand_names(self, node_id: str, fallback: list[str]) -> list[str]:
        return [self.sentence(f"{node_id}#{i}", 4) for i in range(len(fallback))]

    def system_name(self, signature: str, fallback: str) -> str:
        return " ".join(w.capitalize() for w in self.words(signature, 2))

    def outcome_name(self, region_id: str, fallback: str) -> str:
        return fallback

    def failure_label(self, region_id: str, catch_node: str, fallback: str) -> str:
        return fallback

    def lane_name(self, package: str, fallback: str) -> str:
        return fallback

    def status(self) -> NarrationStatus:
        return {"source": "lorem", "narrated": 0, "missing": 0, "stale": 0}
