# page-map — Resolve WebSphere Portal Pages to JSF Views

Joins two XML sources to answer "which view file backs this portal page?".

```
page-map --app-dir <dir> --portal-xml-dir <dir> [--view-param NAME] [--output FILE]
```

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--app-dir` | yes | Root scanned recursively for `WEB-INF/portlet.xml` descriptors |
| `--portal-xml-dir` | yes | Directory of WebSphere Portal XMLAccess export files (`*.xml`) |
| `--view-param` | no | init-param name holding the view path (default `com.ibm.faces.portlet.page.view`) |
| `--output` | no | Write JSON to this file instead of stdout |

## Input

Both sources are read namespace-agnostically, by local tag name. Real `portlet.xml` always
carries a default namespace and XMLAccess exports usually do, so this is the normal case rather
than a fallback.

The join never goes straight from a page to a portlet name — the export refers to placements by
object ID:

```
portletinstance/@portletref -> portlet/@objectid -> portlet/@name -> init-param view path
```

## Output

```json
{
  "pages": [
    { "unique_name": "example.page.search",
      "title": "Search",
      "path": [["Top Level"], ["Parent Section"], ["Child Section"]],
      "portlets": [
        { "portlet_name": "SearchPortlet", "view": "/search/SearchView.xhtml" },
        { "portlet_name": "LegacyPortlet", "view": "" }
      ] }
  ],
  "collisions": [
    { "portlet_name": "SearchPortlet",
      "views": ["/admin/AdminSearchView.xhtml", "/search/SearchView.xhtml"] }
  ],
  "unreadable": []
}
```

- **`view` is `""`, never `null`**, when `portlet.xml` declares no view init-param for that portlet.
- **`path`** is the page's ancestor titles, root-first, resolved via `content-parentref` across
  every readable export file (an ancestor's real definition often lives in a different file than
  the page that descends from it — subtree exports commonly `action="locate"`-reference an
  ancestor by objectid without re-exporting it). Each level is a list rather than a single string:
  ordinarily one title, but more when two exports genuinely disagree on that ancestor's label.
  Both are kept; picking one would be an arbitrary, sort-order-dependent decision this tool
  doesn't make for you. A locate-only stub (no title) never contributes a variant and never blanks
  out a real one found elsewhere.
- **Pages with no portlet instances are omitted**, as are `content-node`s whose `type` is neither
  `page` nor `staticpage` (e.g. `label` — a pure navigation folder with no content of its own — or
  `urlpage` — an external-URL redirect with no JSF view to resolve).
- **`collisions`** names each portlet-name that two WARs describe differently. A portlet-name is
  only unique within its WAR, so two WARs may legitimately claim the same one. Both globs are
  walked in sorted path order and the first claim is kept, which makes the result deterministic;
  the entry here is what that determinism discarded. WARs that agree are not a collision.
- **`unreadable`** names every XML file that would not parse. A `WEB-INF` routinely holds odd or
  truncated XML, so this is tolerated rather than fatal — but a run in which every view is empty
  is then explainable instead of a mystery.

## Examples

```bash
# Straight to stdout
page-map --app-dir ./wars --portal-xml-dir ./portal-exports

# A non-IBM view parameter
page-map --app-dir ./wars --portal-xml-dir ./exports --view-param my.own.view.param

# Which pages resolved to nothing?
page-map --app-dir ./wars --portal-xml-dir ./exports \
  | jq '.pages[] | select(any(.portlets[]; .view == "")) | .unique_name'

# Did anything fail to parse, or disagree?
page-map --app-dir ./wars --portal-xml-dir ./exports | jq '{unreadable, collisions}'
```

## Notes

Output order follows sorted path order for both inputs, so two runs over the same tree produce
byte-identical JSON. `test-fixtures/tests/test_page_map.sh` asserts that by comparing two runs,
and covers the namespaced, object-ID-indirect shape the unit tests do not.
