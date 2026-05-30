"""Jimple IR expression parser — pure functions.

Parses Jimple statement strings from DDG JSON into structured expression descriptors.
These descriptors are then mapped to prolog_model expression dataclasses by the extractor.
"""

import re
from dataclasses import dataclass, field as dc_field


@dataclass(frozen=True)
class ParsedExpr:
    """Lightweight descriptor for a parsed Jimple expression.

    Uses keyword-only fields so each pattern populates only relevant attributes.
    """

    kind: str = ""
    value: str = ""
    var: str = ""
    object_var: str = ""
    field_sig: str = ""
    type_name: str = ""
    size_var: str = ""
    index_var: str = ""
    left: str = ""
    op: str = ""
    right: str = ""


@dataclass
class ParsedInvoke:
    """Parsed invocation expression."""

    invoke_kind: str  # virtual, static, interface, special
    receiver: str  # receiver var or "no_receiver" for static
    args: list[str]  # argument expressions as raw strings


# === Regex patterns ===

_STRING_CONST = re.compile(r'^"((?:[^"\\]|\\.)*)"$')
_INT_CONST = re.compile(r"^(-?\d+)$")
_LONG_CONST = re.compile(r"^(-?\d+)L$")
_FLOAT_CONST = re.compile(r"^(-?\d+\.\d+)F$")
_DOUBLE_CONST = re.compile(r"^(-?\d+\.\d+)$")
_NULL_CONST = re.compile(r"^null$")
_CAUGHT_EXCEPTION = re.compile(r"^@caughtexception$")
_NEW_OBJECT = re.compile(r"^new\s+(.+)$")
_NEW_ARRAY = re.compile(r"^newarray\s+\((.+?)\)\[(.+?)\]$")
_CAST = re.compile(r"^\((.+?)\)\s+(.+)$")
_INSTANCEOF = re.compile(r"^(.+?)\s+instanceof\s+(.+)$")
_LENGTHOF = re.compile(r"^lengthof\s+(.+)$")
_NEG = re.compile(r"^neg\s+(.+)$")
_FIELD_READ = re.compile(r"^(.+?)\.\s*(<[^>]+>)$")
_STATIC_FIELD_READ = re.compile(r"^(<[^>]+>)$")
_ARRAY_READ = re.compile(r"^(.+?)\[(.+?)\]$")
_BINOP = re.compile(r"^(.+?)\s+([\+\-\*/%&\|\^]|<<|>>|>>>|cmp|cmpg|cmpl)\s+(.+)$")
# Variable: starts with $ or letter, may contain # digits
_VAR = re.compile(r"^(\$?\w[\w#]*)$")


def parse_rhs(rhs: str) -> ParsedExpr | None:
    """Parse the RHS of a Jimple assignment into a ParsedExpr."""
    rhs = rhs.strip()

    # String constant
    m = _STRING_CONST.match(rhs)
    if m:
        return ParsedExpr(kind="const_string", value=m.group(1))

    # Null
    if _NULL_CONST.match(rhs):
        return ParsedExpr(kind="const_null")

    # Caught exception
    if _CAUGHT_EXCEPTION.match(rhs):
        return ParsedExpr(kind="caught_exception")

    # New object
    m = _NEW_OBJECT.match(rhs)
    if m:
        return ParsedExpr(kind="new", type_name=m.group(1).strip())

    # New array
    m = _NEW_ARRAY.match(rhs)
    if m:
        return ParsedExpr(kind="new_array", type_name=m.group(1), size_var=m.group(2))

    # Cast
    m = _CAST.match(rhs)
    if m:
        return ParsedExpr(kind="cast", var=m.group(2).strip(), type_name=m.group(1))

    # Instanceof
    m = _INSTANCEOF.match(rhs)
    if m:
        return ParsedExpr(
            kind="instanceof", var=m.group(1).strip(), type_name=m.group(2).strip()
        )

    # Lengthof
    m = _LENGTHOF.match(rhs)
    if m:
        return ParsedExpr(kind="length", var=m.group(1).strip())

    # Neg
    m = _NEG.match(rhs)
    if m:
        return ParsedExpr(kind="neg", var=m.group(1).strip())

    # Instance field read: var.<sig>
    m = _FIELD_READ.match(rhs)
    if m:
        return ParsedExpr(
            kind="field_read", object_var=m.group(1).strip(), field_sig=m.group(2)
        )

    # Static field read: <sig> (bare angle-bracket signature)
    m = _STATIC_FIELD_READ.match(rhs)
    if m:
        return ParsedExpr(kind="static_field_read", field_sig=m.group(1))

    # Array read: var[index]
    m = _ARRAY_READ.match(rhs)
    if m:
        return ParsedExpr(
            kind="array_read", var=m.group(1).strip(), index_var=m.group(2).strip()
        )

    # Binary operation
    m = _BINOP.match(rhs)
    if m:
        return ParsedExpr(
            kind="binop",
            left=m.group(1).strip(),
            op=m.group(2),
            right=m.group(3).strip(),
        )

    # Integer constant
    m = _INT_CONST.match(rhs)
    if m:
        return ParsedExpr(kind="const_int", value=m.group(1))

    # Variable reference (must come after everything else)
    m = _VAR.match(rhs)
    if m:
        return ParsedExpr(kind="var", var=m.group(1))

    return None


# === Invoke parsing ===

_INVOKE_PREFIX = re.compile(r"^(static|virtual|interface|special)invoke\s+")


def _split_invoke_args(args_str: str) -> list[str]:
    """Split comma-separated invoke arguments, respecting nested parens and quotes."""
    if not args_str.strip():
        return []
    args = []
    depth = 0
    current = []
    in_string = False
    for ch in args_str:
        if ch == '"' and (not current or current[-1] != "\\"):
            in_string = not in_string
            current.append(ch)
        elif in_string:
            current.append(ch)
        elif ch == "(":
            depth += 1
            current.append(ch)
        elif ch == ")":
            depth -= 1
            current.append(ch)
        elif ch == "," and depth == 0:
            args.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    if current:
        args.append("".join(current).strip())
    return args


def parse_invoke_expr(stmt: str) -> ParsedInvoke | None:
    """Parse an invoke statement into structured form.

    Handles: staticinvoke, virtualinvoke, interfaceinvoke, specialinvoke.
    Correctly handles nested angle brackets (e.g., <init>).
    """
    stmt = stmt.strip()
    m = _INVOKE_PREFIX.match(stmt)
    if not m:
        return None
    invoke_kind = m.group(1)
    rest = stmt[m.end() :]

    # Find the method signature: <...> with balanced angle brackets
    # rest is either "receiver.<sig>(args)" or "<sig>(args)" for static
    sig_start = rest.index("<")

    # Everything before the '<' (minus the dot) is the receiver
    before_sig = rest[:sig_start]
    if before_sig.endswith("."):
        receiver = before_sig[:-1].strip()
    elif before_sig.strip() == "":
        receiver = "no_receiver"
    else:
        receiver = before_sig.strip() or "no_receiver"

    # Find matching '>' for the signature by counting angle bracket depth
    depth = 0
    sig_end = -1
    for i in range(sig_start, len(rest)):
        if rest[i] == "<":
            depth += 1
        elif rest[i] == ">":
            depth -= 1
            if depth == 0:
                sig_end = i
                break

    if sig_end == -1:
        return None

    # After the signature, there should be (args)
    after_sig = rest[sig_end + 1 :]
    # Strip the outer parens to get args
    args_start = after_sig.index("(")
    args_end = after_sig.rindex(")")
    args_str = after_sig[args_start + 1 : args_end]
    args = _split_invoke_args(args_str)

    return ParsedInvoke(invoke_kind=invoke_kind, receiver=receiver, args=args)


# === Branch condition parsing ===

_BRANCH_CMP = re.compile(r"^(.+?)\s*(==|!=|<=|>=|<|>)\s*(.+)$")


def parse_branch_condition(cond: str) -> ParsedExpr | None:
    """Parse a branch condition like '$stack20 != 0'."""
    m = _BRANCH_CMP.match(cond.strip())
    if not m:
        return None
    return ParsedExpr(
        kind="cmp_const",
        var=m.group(1).strip(),
        op=m.group(2),
        value=m.group(3).strip(),
    )


# === Full statement parsing (for DDG stmt field) ===


def parse_assign_rhs(stmt: str) -> tuple[str, ParsedExpr | None]:
    """Parse a full assignment stmt 'lhs = rhs', return (lhs, parsed_rhs).

    For field writes like 'this.<C: T f> = rhs', lhs includes the field reference.
    """
    # Find the assignment operator (first ' = ' that isn't inside angle brackets)
    depth = 0
    for i, ch in enumerate(stmt):
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        elif ch == "=" and depth == 0 and i > 0 and stmt[i - 1] == " ":
            if i + 1 < len(stmt) and stmt[i + 1] == " ":
                lhs = stmt[: i - 1].strip()
                rhs = stmt[i + 2 :].strip()
                return lhs, parse_rhs(rhs)
    return stmt, None
