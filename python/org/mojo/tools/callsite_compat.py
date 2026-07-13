"""Transitional shim: read a callsites value that may be a scalar line or a line list.

buildcg's `callsites` value changed from a single line to a sorted list of every line at which the
caller invokes that callee. Consumers are migrated to use the whole list in a later step; until then
this preserves their existing single-line behaviour by taking the first (lowest) line.
"""


def first_line(value: int | list[int]) -> int:
    """The single call-site line a legacy consumer expects. 0 when unknown."""
    if isinstance(value, list):
        return value[0] if value else 0
    return value or 0
