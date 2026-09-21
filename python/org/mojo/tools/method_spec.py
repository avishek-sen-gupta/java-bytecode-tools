"""One self-contained string naming one method -- the Python twin of buildcg's RootSpec.

Three forms, decided in this order:

  '<C: R m(A)>'   an exact signature. Decided FIRST, by the leading '<', because a signature
                  carries colons of its own and 'int)>' would otherwise be picked apart looking
                  for a line number.
  C#m             a class and a method name.
  C:42            a class and any line inside the method wanted.
"""

import re
from collections.abc import Mapping, Set
from dataclasses import dataclass
from enum import Enum

SIGNATURE_PREFIX = "<"
METHOD_SEPARATOR = "#"
LINE_SEPARATOR = ":"


class SpecForm(Enum):
    SIGNATURE = "signature"
    CLASS_AND_METHOD = "class_and_method"
    CLASS_AND_LINE = "class_and_line"


@dataclass(frozen=True)
class MethodSpec:
    form: SpecForm
    text: str
    signature: str = ""
    class_name: str = ""
    method_name: str = ""
    line: int = 0


def _malformed(text: str) -> ValueError:
    return ValueError(
        f"'{text}' names no method. Write one of '<C: R m(A)>', 'C#methodName' or "
        "'C:lineNumber'."
    )


def parse_method_spec(text: str) -> MethodSpec:
    if text.startswith(SIGNATURE_PREFIX):
        return MethodSpec(form=SpecForm.SIGNATURE, text=text, signature=text)

    if METHOD_SEPARATOR in text:
        class_name, _, method_name = text.partition(METHOD_SEPARATOR)
        if not class_name or not method_name:
            raise _malformed(text)
        return MethodSpec(
            form=SpecForm.CLASS_AND_METHOD,
            text=text,
            class_name=class_name,
            method_name=method_name,
        )

    class_name, _, line_text = text.rpartition(LINE_SEPARATOR)
    if not class_name or not line_text.isdigit():
        raise _malformed(text)
    return MethodSpec(
        form=SpecForm.CLASS_AND_LINE,
        text=text,
        class_name=class_name,
        line=int(line_text),
    )


def _declared_in(class_name: str, sig: str) -> bool:
    return sig.startswith(f"{SIGNATURE_PREFIX}{class_name}: ")


def _named(method_name: str, sig: str) -> bool:
    return re.search(rf"\s{re.escape(method_name)}\(", sig) is not None


def _span(sig: str, method_lines: Mapping[str, Mapping[str, int]]) -> tuple[int, int]:
    lines = method_lines.get(sig, {})
    return lines.get("line_start", 0), lines.get("line_end", 0)


def _spans_line(
    sig: str, line: int, method_lines: Mapping[str, Mapping[str, int]]
) -> bool:
    start, end = _span(sig, method_lines)
    return 0 < start <= line <= end


def _width(sig: str, method_lines: Mapping[str, Mapping[str, int]]) -> int:
    start, end = _span(sig, method_lines)
    return end - start


def _ambiguous(spec: MethodSpec, candidates: list[str]) -> ValueError:
    return ValueError(
        f"'{spec.text}' is ambiguous; it matches\n  "
        + "\n  ".join(candidates)
        + "\nPass the exact signature instead."
    )


def _single(spec: MethodSpec, candidates: list[str]) -> str:
    if len(candidates) > 1:
        raise _ambiguous(spec, candidates)
    return candidates[0] if candidates else ""


def _innermost(
    spec: MethodSpec,
    candidates: list[str],
    method_lines: Mapping[str, Mapping[str, int]],
) -> str:
    """A lambda's body lies inside its enclosing method's line range, so a line in the lambda
    is spanned by both. The narrowest span is the body the line actually belongs to."""
    if not candidates:
        return ""
    narrowest = min(_width(sig, method_lines) for sig in candidates)
    return _single(
        spec, [sig for sig in candidates if _width(sig, method_lines) == narrowest]
    )


def resolve_method_spec(
    spec: MethodSpec,
    all_sigs: Set[str],
    method_lines: Mapping[str, Mapping[str, int]],
) -> str:
    """The one signature `spec` names, or "" when the graph holds none. Raises ValueError when
    it names several, rather than picking one out of set order."""
    if spec.form == SpecForm.SIGNATURE:
        return spec.signature if spec.signature in all_sigs else ""

    in_class = sorted(sig for sig in all_sigs if _declared_in(spec.class_name, sig))
    if spec.form == SpecForm.CLASS_AND_METHOD:
        return _single(spec, [sig for sig in in_class if _named(spec.method_name, sig)])

    return _innermost(
        spec,
        [sig for sig in in_class if _spans_line(sig, spec.line, method_lines)],
        method_lines,
    )
