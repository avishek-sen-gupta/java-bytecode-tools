#!/usr/bin/env bash
# Test: src-xcfg on the checkout demo app, then src-xcfg-webgl, end to end on real output.
#
# The checkout app is the fixture src-xcfg-webgl is documented against (docs/tools/src-xcfg-webgl.md)
# and is larger than the com.example.app fixture, so it is the only place the sfdp layout is
# exercised on a graph big enough for placement to mean anything.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "src-xcfg-webgl"

CHECKOUT="$FIXTURE/checkout"
ROOT='com.example.checkout.web.CheckoutController#submit'
if SRC_XCFG_JAVA_OPTS="-Xmx1g" "$REPO_ROOT/scripts/src-xcfg.sh" --src-root "$CHECKOUT" --root "$ROOT" \
        --output "$OUT/checkout.json" 2>"$OUT/checkout-err.txt"; then
    pass "src-xcfg builds the checkout flow"
else
    fail "src-xcfg failed on the checkout app" "$(tail -3 "$OUT/checkout-err.txt")"
fi

if $UV src-xcfg-webgl --input "$OUT/checkout.json" --output "$OUT/webgl.html" 2>"$OUT/webgl-err.txt" \
        && grep -q "<h1>&lt;com.example.checkout.web.CheckoutController: " "$OUT/webgl.html"; then
    pass "src-xcfg-webgl lays out the flow with an escaped title"
else
    fail "src-xcfg-webgl failed" "$(tail -3 "$OUT/webgl-err.txt")"
fi

python3 - "$OUT/checkout.json" "$OUT/webgl.html" > "$OUT/webgl-facts.txt" <<'PY'
import json, re, sys
graph = json.load(open(sys.argv[1]))
webgl = open(sys.argv[2]).read()
nodes = json.loads(re.search(r"const NODES = (.*?);\n", webgl).group(1))
placed = sum(1 for n in nodes if n[2:4] != [0.0, 0.0])
print(f"{placed}/{len(graph['nodes'])}", len(nodes))
PY

read -r placed webgl_nodes < "$OUT/webgl-facts.txt"
assert_eq() { if [ "$2" = "$3" ]; then pass "$1: $3"; else fail "$1" "expected '$3', got '$2'"; fi; }
assert_eq "webgl nodes placed by sfdp" "$placed" "$webgl_nodes/$webgl_nodes"

report
