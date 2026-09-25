#!/usr/bin/env bash
# Test: src-xcfg on the checkout demo app, then flow-explain, end to end on real output.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "flow-explain"

CHECKOUT="$FIXTURE/checkout"
ROOT='com.example.checkout.web.CheckoutController#submit'
if SRC_XCFG_JAVA_OPTS="-Xmx1g" "$REPO_ROOT/scripts/src-xcfg.sh" --src-root "$CHECKOUT" --root "$ROOT" \
        --output "$OUT/checkout.json" 2>"$OUT/checkout-err.txt"; then
    pass "src-xcfg builds the checkout flow"
else
    fail "src-xcfg failed on the checkout app" "$(tail -3 "$OUT/checkout-err.txt")"
fi

if $UV flow-explain --input "$OUT/checkout.json" --output "$OUT/checkout.html" 2>"$OUT/explain-err.txt"; then
    pass "flow-explain writes the page"
else
    fail "flow-explain failed" "$(tail -3 "$OUT/explain-err.txt")"
fi

if $UV flow-narrate --input "$OUT/checkout.json" --output "$OUT/checkout.jsonl" --backend lorem 2>"$OUT/narrate-err.txt" \
        && $UV flow-explain --input "$OUT/checkout.json" --output "$OUT/narrated.html" \
            --narration "$OUT/checkout.jsonl" 2>"$OUT/narrated-err.txt" \
        && grep -q "narration: 81 narrated · 0 missing · 0 stale" "$OUT/narrated-err.txt"; then
    pass "flow-narrate then flow-explain --narration fills every text"
else
    fail "narrated page is incomplete" "$(tail -2 "$OUT/narrate-err.txt" "$OUT/narrated-err.txt")"
fi

python3 - "$OUT/checkout.html" > "$OUT/explain-facts.txt" <<'PY'
import json, re, sys
page = open(sys.argv[1]).read()
vm = json.loads(re.search(r'<script id="vm" type="application/json">(.*?)</script>', page, re.S).group(1))
tables = [r["method"] for r in vm["rules"] if r["table"]["rows"]]
outside = [l["sub"] for l in vm["lanes"]["lanes"] if l["outside"]]
print(vm["rootTitle"], len(vm["chapters"]), ",".join(tables), ",".join(outside), len(vm["spine"]))
PY
read -r title chapters tables outside stations < "$OUT/explain-facts.txt"
assert_eq() { if [ "$2" = "$3" ]; then pass "$1: $3"; else fail "$1" "expected '$3', got '$2'"; fi; }
assert_eq "root" "$title" "CheckoutController.submit"
assert_eq "chapters" "$chapters" "8"
assert_eq "decision tables" "$tables" "CheckoutController.submit,OrderService.find,ShippingPolicy.choose"
assert_eq "outside systems" "$outside" "PaymentGateway,MailClient"
assert_eq "overview stations" "$stations" "9"

report
