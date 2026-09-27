#!/usr/bin/env bash
# Test: page-map, run as the installed console script over namespaced XML.
#
# The pytest suite feeds it hand-written strings, and a fixture agrees with whatever shape you
# wrote into it. The upstream here is a WebSphere Portal instance rather than another tool in this
# repo, and a client's export must never enter it -- so these fixtures are synthetic, but
# namespaced and indirect in the ways real exports are, and the tool is driven through its real
# entry point rather than by importing it.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"

PORTAL="$FIXTURE/portal"
mkdir -p "$OUT/page-map"

echo "page-map: namespaced portlet.xml and XMLAccess export"

$UV page-map \
  --app-dir "$PORTAL/wars" \
  --portal-xml-dir "$PORTAL/export" \
  --output "$OUT/page-map/map.json" 2>/dev/null

# Both XML sources carry a default namespace. If the namespace-stripping helpers regressed, every
# lookup would come back empty and this count would be 0 rather than wrong-but-plausible.
assert_json_field "$OUT/page-map/map.json" '.pages | length' "1" \
  "one staticpage survives: urlpage skipped, portlet-less staticpage omitted"

assert_json_field "$OUT/page-map/map.json" '.pages[0].unique_name' "example.page.search" \
  "the page is identified by its uniquename"

assert_json_field "$OUT/page-map/map.json" '.pages[0].title' "Search" \
  "the title comes from localedata, through the namespace"

assert_json_field "$OUT/page-map/map.json" '[.pages[0].portlets[].portlet_name] | join(",")' \
  "SearchPortlet,LegacyPortlet" \
  "portletref resolved through objectid to name, in placement order"

# A portlet with no view init-param. The empty string is the contract; a null here would mean the
# null-object rule was dropped somewhere between the parser and the JSON.
assert_json_field "$OUT/page-map/map.json" \
  '[.pages[0].portlets[] | select(.portlet_name == "LegacyPortlet") | .view] | join("|")' "" \
  "a portlet with no view init-param resolves to the empty string, not null"

assert_json_field "$OUT/page-map/map.json" \
  '.pages[0].portlets[0].view' "/admin/AdminSearchView.xhtml" \
  "the colliding name keeps the first WAR in sorted order (adminwar before searchwar)"

echo ""
echo "page-map: two WARs claiming one portlet-name are reported, not silently resolved"

assert_json_field "$OUT/page-map/map.json" '.collisions | length' "1" \
  "the disagreement is surfaced"

assert_json_field "$OUT/page-map/map.json" \
  '[.collisions[0].views[]] | join(",")' \
  "/admin/AdminSearchView.xhtml,/search/SearchView.xhtml" \
  "both claimed views are named, so the caller can see what was dropped"

assert_json_field "$OUT/page-map/map.json" '.unreadable | length' "0" \
  "every file in the fixture parsed"

echo ""
echo "page-map: output does not vary between runs"

# The defect this fixture exists for was filesystem ordering, which is invisible to a single run.
# Guarding it needs two runs compared -- and a comparison of two files that were never written
# would "differ" for the wrong reason, so the population is asserted above first.
$UV page-map --app-dir "$PORTAL/wars" --portal-xml-dir "$PORTAL/export" \
  --output "$OUT/page-map/again.json" 2>/dev/null

if cmp -s "$OUT/page-map/map.json" "$OUT/page-map/again.json"; then
    pass "two runs over the same tree produce identical JSON"
else
    fail "two runs over the same tree produce identical JSON" \
         "$(diff "$OUT/page-map/map.json" "$OUT/page-map/again.json" | head -5)"
fi

echo ""
echo "page-map: XML that will not parse is named rather than swallowed"

BROKEN="$OUT/page-map/broken"
mkdir -p "$BROKEN/war/WEB-INF"
printf '<portlet-app><portlet><portlet-name>Truncated' > "$BROKEN/war/WEB-INF/portlet.xml"

$UV page-map --app-dir "$BROKEN" --portal-xml-dir "$PORTAL/export" \
  --output "$OUT/page-map/broken.json" 2>/dev/null

assert_json_field "$OUT/page-map/broken.json" '.unreadable | length' "1" \
  "the descriptor that would not parse is named"

assert_json_field "$OUT/page-map/broken.json" \
  '.unreadable[0] | endswith("war/WEB-INF/portlet.xml")' "true" \
  "named by path, so it can be found"

assert_json_field "$OUT/page-map/broken.json" \
  '[.pages[0].portlets[].view] | unique | join("|")' "" \
  "views are empty because nothing was readable -- explainable, not mysterious"

report
