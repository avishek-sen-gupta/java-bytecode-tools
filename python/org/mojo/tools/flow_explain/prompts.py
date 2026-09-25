"""Prompts for each narration kind, and validation of the model's replies."""

import json
from collections.abc import Mapping
import re

from org.mojo.tools.flow_explain.completers import Expected
from org.mojo.tools.flow_explain.requests import NarrationKind, NarrationRequest

# Bump a kind's version when its prompt changes: every stored record of that kind goes stale.
PROMPT_VERSIONS: dict[NarrationKind, int] = {kind: 1 for kind in NarrationKind}

SYSTEM = (
    "You explain what a piece of Java code does to business readers: product owners, analysts and "
    "auditors who will never read the code. Write in plain business language. Never mention Java, "
    "classes, methods, variables, null, exceptions or other programming terms unless the input gives "
    "no other way to say it. Do not invent behaviour the input does not show. Reply with a single "
    "JSON object and nothing else."
)

INSTRUCTIONS: dict[NarrationKind, str] = {
    NarrationKind.REGION: "Summarise what this step does, in one or two sentences. Reuse the summaries "
    "of the nested steps rather than repeating their detail.",
    NarrationKind.CHAPTER: "Summarise what this whole part of the process does for the business, in two "
    "sentences, using the summaries of its steps.",
    NarrationKind.QUESTION: "Rewrite the condition as one plain question a business reader would ask, "
    "whose answers match the listed branches.",
    NarrationKind.ANSWERS: "Name each branch as a short answer to the question (two to four words), keyed "
    "by branch position starting at 0.",
    NarrationKind.OPERANDS: "Name each operand of the condition as a short noun phrase, in the order given.",
    NarrationKind.SYSTEM: "Name the outside system this call goes to, as the business would call it (two "
    "to four words).",
    NarrationKind.OUTCOME: "Name the outcome this exit represents for the business, in two to five words.",
    NarrationKind.FAILURE: "Say in a few words what went wrong, starting with 'If', e.g. 'If the card is "
    "declined'.",
    NarrationKind.LANE: "Name the business area this package of code serves, in one to three words.",
}

SHAPES: dict[NarrationKind, str] = {
    NarrationKind.ANSWERS: '{"answers": {"0": "...", "1": "..."}}',
    NarrationKind.OPERANDS: '{"names": ["...", "..."]}',
}
TEXT_SHAPE = '{"text": "..."}'
FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


def user_prompt(
    request: NarrationRequest, dependency_outputs: Mapping[str, object]
) -> str:
    context = {
        "inputs": request.inputs,
        "nested": {
            k: dependency_outputs[k]
            for k in request.depends_on
            if k in dependency_outputs
        },
    }
    return (
        f"{INSTRUCTIONS[request.kind]}\n\n"
        f"Reply exactly in this shape: {SHAPES.get(request.kind, TEXT_SHAPE)}\n\n"
        f"{json.dumps(context, indent=2, ensure_ascii=False, sort_keys=True)}"
    )


def expected_for(request: NarrationRequest) -> Expected:
    arms = request.inputs.get("arms", [])
    operands = request.inputs.get("operands", [])
    return Expected(
        request.kind,
        arms=len(arms) if isinstance(arms, list) else 0,
        operands=len(operands) if isinstance(operands, list) else 0,
    )


def _non_empty(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def parse_output(
    kind: NarrationKind, reply: str, expected: Expected
) -> dict[str, object]:
    """The reply as the kind's JSON shape; ValueError when it is anything else."""
    try:
        data = json.loads(FENCE.sub("", reply.strip()))
    except json.JSONDecodeError as e:
        raise ValueError(f"not JSON: {e}") from e
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    match kind:
        case NarrationKind.ANSWERS:
            answers = data.get("answers", {})
            wanted = {str(i) for i in range(expected.arms)}
            if (
                not isinstance(answers, dict)
                or set(answers) != wanted
                or not all(_non_empty(v) for v in answers.values())
            ):
                raise ValueError(f"answers must name exactly branches {sorted(wanted)}")
            return {"answers": {k: answers[k].strip() for k in sorted(answers)}}
        case NarrationKind.OPERANDS:
            names = data.get("names", [])
            if (
                not isinstance(names, list)
                or len(names) != expected.operands
                or not all(_non_empty(n) for n in names)
            ):
                raise ValueError(
                    f"names must list exactly {expected.operands} operands"
                )
            return {"names": [n.strip() for n in names]}
        case _:
            text = data.get("text", "")
            if not _non_empty(text):
                raise ValueError("text is missing or empty")
            return {"text": text.strip()}
