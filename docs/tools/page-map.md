# page-map — Which JSF views sit on which portal page

Which view file backs this WebSphere Portal page? `page-map` joins each WAR's `portlet.xml` with
the portal's XMLAccess export and lists, per page, its portlets, their JSF views, and the
cross-page wires between them.

## Quick use

```bash
uv run --project python page-map --app-dir test-fixtures/portal/wars \
  --portal-xml-dir test-fixtures/portal/export --output page-map.json
jq '.pages[] | select(any(.portlets[]; .view == "")) | .unique_name' page-map.json
jq '{unreadable, collisions}' page-map.json
```

## Options

| Option | Meaning |
|---|---|
| `--app-dir <dir>` | Required. Scanned recursively for `WEB-INF/portlet.xml`. |
| `--portal-xml-dir <dir>` | Required. Directory of XMLAccess export files (`*.xml`). |
| `--view-param <name>` | The portlet init-param holding the view path. Default `com.ibm.faces.portlet.page.view`. |
| `--output <file>` | Write JSON here instead of stdout. |

## Output

From the Quick use above:

```json
{
  "pages": [
    {"unique_name": "example.page.search", "title": "Search", "path": [],
     "portlets": [
       {"portlet_name": "SearchPortlet", "view": "/admin/AdminSearchView.xhtml"},
       {"portlet_name": "LegacyPortlet", "view": ""}
     ],
     "wires": []}
  ],
  "collisions": [
    {"portlet_name": "SearchPortlet",
     "views": ["/admin/AdminSearchView.xhtml", "/search/SearchView.xhtml"]}
  ],
  "unreadable": []
}
```

- `view` is `""`, never `null`, when the portlet declares no view init-param.
- `path` is the page's ancestor titles, root first. Each level is a list: usually one title, more
  when two export files disagree on it (both are kept).
- `wires` are the cross-page wires touching this page's portlets: `from_portlet`, `from_view`,
  `event`, `to_portlet`, `to_view`.
- `collisions` names each portlet name two WARs describe differently; the first claim in sorted
  path order wins. WARs that agree are not a collision.
- `unreadable` lists XML files that would not parse — tolerated, so a run full of empty views is
  explainable.

## Known limitations

- **Portlet names are unique only within a WAR**, so a collision is resolved by path order, not
  by knowing which WAR the page uses. Check `collisions`.
- **Pages without portlets are omitted**, as are content nodes that are neither `page` nor
  `staticpage` (navigation `label`s, external `urlpage`s).

## Related tools

- [`jspmap`](jspmap.md) — map a view's EL expressions to Java.
- Recipe: [which Java code does this page call](../recipes.md#which-java-code-does-this-jspjsf-page-call).

## Details

Both XML sources are read by local tag name, ignoring namespaces: real `portlet.xml` always
declares one and exports usually do. A page reaches its portlets through object IDs:

```text
portletinstance/@portletref -> portlet/@objectid -> portlet/@name -> init-param view path
```

Ancestors resolve through `content-parentref` across every readable export file — a subtree
export often references an ancestor (`action="locate"`) defined in another file. A locate-only stub
without a title never adds or blanks a title.

Output follows sorted path order for both inputs, so runs over the same tree are byte-identical;
`test-fixtures/tests/test_page_map.sh` checks this.
