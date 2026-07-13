"""Transitional shim: read a callsites value that may be a scalar line, a line list, or a list of
{stmtId, line} call-site objects.

buildcg's `callsites` value changed from a single line, to a sorted list of lines, to a sorted list
of {stmtId, line} objects -- one per invoke STATEMENT (a call site is an invoke statement, not a
(callee, line) pair; two invokes of the same callee on one line are two call sites). Consumers are
migrated to use the whole list in a later step; until then this preserves their existing
single-line behaviour by taking the first (lowest) line.

`db_index/calltree_loader.load_callsites` still returns plain scalars (read straight from DuckDB),
so the `int` and `list[int]` branches stay live -- this is not dead compatibility code.
"""


def first_line(value: int | list[int] | list[dict]) -> int:
    """The single call-site line a legacy consumer expects. 0 when unknown."""
    if not isinstance(value, list):
        return value or 0
    if not value:
        return 0
    head = value[0]
    return (head.get("line", 0) if isinstance(head, dict) else head) or 0
