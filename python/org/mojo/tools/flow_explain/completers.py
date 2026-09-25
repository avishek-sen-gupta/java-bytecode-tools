"""Model backends for the narration stage."""

import json
from dataclasses import dataclass
from typing import Protocol

from org.mojo.tools.flow_explain.narrator import LoremNarrator
from org.mojo.tools.flow_explain.requests import NarrationKind

DEFAULT_MAX_TOKENS = 2048


@dataclass(frozen=True)
class Expected:
    """The reply shape a request needs: its kind, and how many answers or names it must name."""

    kind: NarrationKind
    arms: int = 0
    operands: int = 0


@dataclass(frozen=True)
class Completion:
    text: str
    input_tokens: int
    output_tokens: int


class Completer(Protocol):
    def complete(self, system: str, user: str, expected: Expected) -> Completion: ...


class LiteLLMCompleter:
    """Any LiteLLM model; for Bedrock, `bedrock/<model id>` with AWS credentials in the environment."""

    def __init__(self, model: str, max_tokens: int = DEFAULT_MAX_TOKENS):
        self.model = model
        self.max_tokens = max_tokens

    def complete(self, system: str, user: str, expected: Expected) -> Completion:
        import litellm  # imported here so offline runs and tests never load it

        response = litellm.completion(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            max_tokens=self.max_tokens,
        )
        if not isinstance(response, litellm.ModelResponse):
            raise TypeError(
                f"expected a complete response, got {type(response).__name__}"
            )
        usage = getattr(response, "usage", None)
        return Completion(
            response.choices[0].message.content or "",
            getattr(usage, "prompt_tokens", 0) or 0,
            getattr(usage, "completion_tokens", 0) or 0,
        )


class LoremCompleter:
    """Offline stand-in: a valid reply of the right shape, seeded by the prompt."""

    def __init__(self):
        self.lorem = LoremNarrator()

    def complete(self, system: str, user: str, expected: Expected) -> Completion:
        words = self.lorem.words(user, 3)
        match expected.kind:
            case NarrationKind.ANSWERS:
                output: dict[str, object] = {
                    "answers": {
                        str(i): " ".join(
                            self.lorem.words(f"{user}#{i}", 2)
                        ).capitalize()
                        for i in range(expected.arms)
                    }
                }
            case NarrationKind.OPERANDS:
                output = {
                    "names": [
                        " ".join(self.lorem.words(f"{user}#{i}", 3)).capitalize()
                        for i in range(expected.operands)
                    ]
                }
            case NarrationKind.QUESTION:
                output = {"text": self.lorem.sentence(user, 6) + "?"}
            case NarrationKind.REGION | NarrationKind.CHAPTER:
                output = {"text": self.lorem.sentence(user, 12) + "."}
            case _:
                output = {"text": " ".join(words).capitalize()}
        return Completion(json.dumps(output), len(user) // 4, 20)
