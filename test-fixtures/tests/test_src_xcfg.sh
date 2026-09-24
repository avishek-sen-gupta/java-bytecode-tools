#!/usr/bin/env bash
# Test: src-xcfg's call edges agree with buildcg's CHA call graph over the fixture sources.
#
# Independent sources: src-xcfg resolves from javac-attributed source; buildcg from bytecode via
# SootUp. For every buildcg caller, src-xcfg is run from that root and its source-backed call
# targets for that method must equal buildcg's callees. <clinit> targets are excluded (src-xcfg
# never makes class initialisation a call edge) and counted.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "src-xcfg"

X="$REPO_ROOT/scripts/src-xcfg.sh"
mkdir -p "$OUT/xcfg"

jq -r '.callees | keys[]' "$OUT/callgraph.json" > "$OUT/xcfg-roots.txt"
n=0
while IFS= read -r root; do
    n=$((n + 1))
    if ! SRC_XCFG_JAVA_OPTS="-Xmx1g" "$X" --src "$FIXTURE/src" --root "$root" \
            --output "$OUT/xcfg/$n.json" 2>>"$OUT/xcfg-err.txt"; then
        fail "src-xcfg failed for root $root" "$(tail -3 "$OUT/xcfg-err.txt")"
    fi
done < "$OUT/xcfg-roots.txt"

python3 - "$OUT/callgraph.json" "$OUT"/xcfg/*.json > "$OUT/xcfg-compare.txt" <<'EOF'
import json
import sys

CLASS_INITIALIZER = " <clinit>()>"
# SootUp's CHA also offers an interface default method when a superclass already supplies the
# method (BwTagSub extends BwTagBase implements BwDefaultTag): JVMS resolution picks the superclass
# method, so src-xcfg omits it. Pinned here so a change on either side is noticed.
KNOWN_BUILDCG_ONLY = {
    (
        "<com.example.app.BwIndirectCaller: java.lang.String viaDefaultingSubclass(com.example.app.BwTagBase)>",
        "<com.example.app.BwDefaultTag: java.lang.String tag()>",
    )
}
callees = json.load(open(sys.argv[1]))["callees"]
targets = {}
for path in sys.argv[2:]:
    graph = json.load(open(path))
    method_of = {n["id"]: n["method"] for n in graph["nodes"]}
    opaque = {n["id"] for n in graph["nodes"] if n["kind"] == "opaque"}
    for node in graph["nodes"]:
        if node["kind"] == "entry":
            targets.setdefault(node["method"], set())
    for edge in graph["edges"]:
        if edge["kind"] == "call" and edge["to"] not in opaque:
            targets[method_of[edge["from"]]].add(method_of[edge["to"]])
excluded = sum(1 for v in callees.values() for t in v if t.endswith(CLASS_INITIALIZER))
expected = {
    c: {t for t in v if not t.endswith(CLASS_INITIALIZER) and (c, t) not in KNOWN_BUILDCG_ONLY}
    for c, v in callees.items()
}
stale = [pair for pair in KNOWN_BUILDCG_ONLY if pair[1] not in callees.get(pair[0], [])]
common = [c for c in expected if c in targets]
bad = [c for c in common if targets[c] != expected[c]]
print(len(bad) + len(stale), len(common), len(expected), excluded)
for pair in stale:
    print("known divergence no longer present in buildcg:", pair)
for c in bad:
    print(c, "src-xcfg only:", sorted(targets[c] - expected[c]), "buildcg only:", sorted(expected[c] - targets[c]))
EOF

read -r bad common total excluded < "$OUT/xcfg-compare.txt"
if [ "$common" -eq "$total" ] && [ "$common" -gt 0 ] && [ "$bad" -eq 0 ]; then
    pass "call edges match buildcg: 0 mismatched / $common callers ($excluded <clinit> targets excluded, 1 known CHA over-approximation pinned)"
else
    fail "call edges differ from buildcg: $bad mismatched / $common of $total callers" \
        "$(tail -n +2 "$OUT/xcfg-compare.txt" | head -10)"
fi

if $UV src-xcfg-to-dot --input "$OUT/xcfg/1.json" --output "$OUT/xcfg-1.dot" 2>/dev/null \
        && grep -q "subgraph cluster_0" "$OUT/xcfg-1.dot"; then
    pass "src-xcfg-to-dot renders real src-xcfg output"
else
    fail "src-xcfg-to-dot failed on real src-xcfg output" "$OUT/xcfg/1.json"
fi


# Generated dispatch code has else-if chains thousands of arms long; javac compiles them, and so
# must src-xcfg with its launcher defaults (both recurse once per arm).
mkdir -p "$OUT/chain/demo"
python3 - "$OUT/chain/demo/Chain.java" <<'EOF'
import sys

arms = "\n".join(f"    else if (x == {i}) {{ y = {i}; }}" for i in range(1, 3000))
source = f"package demo;\nclass Chain {{\n  int f(int x) {{\n    int y = 0;\n    if (x == 0) {{ y = -1; }}\n{arms}\n    return y;\n  }}\n}}\n"
open(sys.argv[1], "w").write(source)
EOF
if "$X" --src "$OUT/chain" --root 'demo.Chain#f' --output "$OUT/chain.json" 2>"$OUT/chain-err.txt"; then
    pass "a 3000-arm else-if chain builds with the launcher defaults"
else
    fail "a 3000-arm else-if chain fails with the launcher defaults" \
        "$(grep -m1 -i -e overflow -e exception "$OUT/chain-err.txt")"
fi

report
