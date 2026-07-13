"""Transitional shim: read a callsites value that may be a scalar line, a line list, or a list of
{stmtId, line} call-site objects.

buildcg's `callsites` value changed from a single line, to a sorted list of lines, to a sorted list
of {stmtId, line} objects -- one per invoke STATEMENT (a call site is an invoke statement, not a
(callee, line) pair; two invokes of the same callee on one line are two call sites). Consumers are
migrated to use the whole list in a later step; until then this preserves their existing
single-line behaviour by taking the lowest line.

`db_index/calltree_loader.load_callsites` still returns plain scalars (read straight from DuckDB),
so the `int` and `list[int]` branches stay live -- this is not dead compatibility code.
"""


def first_line(value: int | list[int] | list[dict]) -> int:
    """The single call-site line a legacy consumer expects: the lowest one. 0 when unknown.

    Computed as a minimum, never as `value[0]`. The list's order is the producer's business:
    buildcg sorts by stmtId string, so the positionally-first entry is NOT the lowest line
    (lexicographically '#s10' precedes '#s3'). Depending on an incidental ordering property
    of the producer is what made this wrong for 14,039 call-site lists on a real corpus.

    Call sites with no source line are skipped rather than treated as line 0, so a synthetic
    or bridge statement cannot mask a sibling call site that does have a line.
    """
    if not isinstance(value, list):
        return value or 0
    lines = [
        (site.get("line", 0) if isinstance(site, dict) else site) or 0 for site in value
    ]
    known = [line for line in lines if line > 0]
    return min(known) if known else 0
