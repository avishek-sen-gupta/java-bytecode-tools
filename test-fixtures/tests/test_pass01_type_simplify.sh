#!/usr/bin/env bash
# Test: pass01_type_simplify — rewrites java.lang.* type names to short form.
# Verifies simplification, non-java.lang unchanged, referential integrity.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
PROLOG_FIXTURES="$REPO_ROOT/prolog/test-fixtures"
PROLOG_LIB="$REPO_ROOT/prolog/lib"
PROLOG_PASSES="$REPO_ROOT/prolog/passes"

# TDD guard: skip if pass not yet implemented
if [ ! -f "$PROLOG_PASSES/pass01_type_simplify.pl" ]; then
    echo "SKIP: pass01_type_simplify.pl not yet implemented"
    exit 0
fi

OUT="$(mktemp -d)"
trap "rm -rf $OUT" EXIT

PASS=0; FAIL=0
pass() { PASS=$((PASS + 1)); echo "  ✓ $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  ✗ $1"; echo "    $2"; }

echo "pass01_type_simplify"

swipl -g "main" "$PROLOG_LIB/driver.pl" -- \
  "$PROLOG_FIXTURES/type_simplify_input.pl" \
  "$PROLOG_PASSES/pass01_type_simplify.pl" \
  "$OUT/output.pl"

if [ $? -eq 0 ]; then
    pass "driver exits 0"
else
    fail "driver exits 0" "exit code was $?"
    echo "Results: $PASS/$((PASS+FAIL)) passed"; exit 1
fi

# java.lang.* types should appear with short names
for simplified in \
    'type(t1,class,"String")' \
    'type(t2,class,"Object")' \
    'type(t3,class,"Integer")'; do
    if grep -qF "$simplified" "$OUT/output.pl"; then
        pass "simplified: $simplified"
    else
        fail "simplified: $simplified" "missing from output"
    fi
done

# original java.lang.* forms in type/3 should be gone
for old in \
    'type(t1,class,"java.lang.String")' \
    'type(t2,class,"java.lang.Object")' \
    'type(t3,class,"java.lang.Integer")'; do
    if grep -qF "$old" "$OUT/output.pl"; then
        fail "removed: $old" "java.lang form still present in type/3"
    else
        pass "removed: $old"
    fi
done

# non-java.lang types should be unchanged
for unchanged in \
    'type(t4,primitive,"int")' \
    'type(t5,class,"com.example.OrderService")' \
    'type(t6,parameterized,"java.util.List")'; do
    if grep -qF "$unchanged" "$OUT/output.pl"; then
        pass "unchanged: $unchanged"
    else
        fail "unchanged: $unchanged" "missing or modified"
    fi
done

# referential integrity: type IDs referenced from other predicates must be intact
for ref in \
    'method_return_type(m1,t1)' \
    'method_param_type(m1,0,t4)' \
    'field_type(f1,t1)' \
    'type_arg(t6,0,t1)'; do
    if grep -qF "$ref" "$OUT/output.pl"; then
        pass "referential integrity: $ref"
    else
        fail "referential integrity: $ref" "missing from output"
    fi
done

echo ""
TOTAL=$((PASS + FAIL))
echo "Results: $PASS/$TOTAL passed"
[ "$FAIL" -eq 0 ] || exit 1
