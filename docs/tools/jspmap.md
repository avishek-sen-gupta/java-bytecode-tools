# jspmap — Which Java code each JSP/JSF expression calls

What Java runs when this page's button is clicked? `jspmap` resolves every EL expression in a set
of JSP/JSF pages through a bean registry and the call graph, and emits the result as the same flat
`{nodes, calls, metadata}` graph as [`calltree`](calltree.md).

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
JBT_HOME="$PWD" uv run --project python jspmap \
  --jsp-dir test-fixtures/jsp --beans test-fixtures/jsp/beans.json \
  --call-graph callgraph.json --classpath test-fixtures/classes \
  --on-unresolved skip --output jspmap.json
jq '.metadata | {unresolved_counts, bean_count, beans_unreadable}' jspmap.json
uv run --project python calltree-print --input jspmap.json
```

`JBT_HOME` must point at this repository.

Pipe a hand-merged registry straight in with `--beans -`:

<!-- corpus-only -->
```bash
uv run --project python merge-beans --jsf jsf-beans.json --spring spring-beans.json \
  | JBT_HOME="$PWD" uv run --project python jspmap --beans - --call-graph callgraph.json \
      --classpath app.jar --jsp-dir WebContent --output jspmap.json
```

## Options

| Option | Meaning |
|---|---|
| `--beans <file>` | Required. The bean registry from [`bean-registry`](../j2ee-pipeline.md#bean-registry--the-short-path) or `merge-beans`; `-` for stdin. |
| `--call-graph <file>` | Required. A whole-program call graph from [`buildcg`](buildcg.md). |
| `--jsp-dir <dir>` | Required. The directory of pages. |
| `--classpath <paths>` | Required. `:`-separated JARs and class directories — the classpath given to `buildcg`. Bean classes are reflected against it without running their code: no static initialisers, no application `BeanInfo` classes. No glob expansion: expand `WEB-INF/lib/*` yourself. |
| `--pattern <regex>` | Expand only Java methods matching this regex. Default `.`, everything. |
| `--jsp-filter <path>` | Analyse only this page, relative to `--jsp-dir`. |
| `--recurse` | With `--jsp-filter`, follow `<jsp:include>` transitively. |
| `--extensions <list>` | Comma-separated regexes matched case-insensitively against a filename's extension. Default `jsp,jspf,xhtml`; `jspx?` covers both `.jsp` and `.jspx`. A leading dot is stripped; an empty value is refused. |
| `--on-unresolved <error\|skip>` | `error` (default) aborts only on bindings a person can fix — see [Unresolved EL](#unresolved-el). `skip` records everything. |
| `--unresolved-output <file>` | Also write every unresolved binding, with its `reason_code`, to this file. |
| `--output <file>` | Write the graph here instead of stdout. |

## Output

- `nodes`, `calls` — JSP, EL-expression and Java method nodes; render with
  [`calltree-print`](calltree-print.md) or [`calltree-to-dot`](calltree-to-dot.md).
- `metadata.unresolved_counts` — unresolved bindings by `reason_code`, plus `checked`, the
  population counted.
- `metadata.unresolved_expressions` — each unresolved binding: `file`, `expression`,
  `reason_code`, `reason`.
- `metadata.beans_unreadable` — **read this first.** Every bean unreadable means `--classpath`
  does not contain the application.

The bindings worth acting on:

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
JBT_HOME="$PWD" uv run --project python jspmap \
  --jsp-dir test-fixtures/jsp --beans test-fixtures/jsp/beans.json \
  --call-graph callgraph.json --classpath test-fixtures/classes \
  --on-unresolved skip --output jspmap.json
jq '.metadata.unresolved_expressions[] | select(.reason_code == "no_such_member")' jspmap.json
```

## Known limitations

- **Needs a whole-program call graph.** A root-seeded graph is refused unless it was seeded from
  every EL entry point (rare); a [`buildcg-to`](buildcg-to.md) graph is refused outright.
- **Only no-arg members bind.** `#{bean.save(item)}` is reported as `method_with_arguments`, not
  graphed.
- **`unknown_bean` is mostly noise** — `dataTable` `var` aliases are not beans.
- **A `--classpath` missing the application looks like an app that binds nothing**, except for
  `beans_unreadable`; `--on-unresolved error` refuses when every bean is unreadable.

## Related tools

- [`bean-registry` and the J2EE pipeline](../j2ee-pipeline.md) — build the `--beans` input.
- [`buildcg`](buildcg.md) — the call graph; [`page-map`](page-map.md) — which views sit on which
  portal page.
- Recipe: [which Java code does this page call](../recipes.md#which-java-code-does-this-jspjsf-page-call).

## Details

### Unresolved EL

An expression that produces no edge gets a machine-readable `reason_code`, because the causes
differ in what you can do about them. Only `no_such_member` is something a person can fix, so it is
the only cause that aborts by default.

| `reason_code` | Meaning | `error` | `skip` |
|---|---|---|---|
| `no_such_member` | The bean resolved but has no readable property or no-arg method of that name: a stale registry or a typo in the page. | **aborts** | records |
| `unknown_bean` | The name is not in the registry — overwhelmingly `dataTable` `var` aliases. | records | records |
| `no_member_referenced` | No member named: `#{bean}` or `#{bean['k']}`. | records | records |
| `implicit_property` | EL's implicit `class` property (`Object.getClass`). | records | records |
| `method_with_arguments` | An EL 2.2 call such as `#{bean.save(item)}`; only no-arg members bind. | records | records |
| `unresolvable_class` | Neither reflection nor the class file could answer: the bean's own class file is missing or unreadable, or the member lives on a missing supertype. | records | records |
| `parse_error` | The EL parser rejected the text. | records | records |
| `not_a_value_expression` | Parsed, but not a property chain — `#{a.b and c.d}`, a comparison, arithmetic. | records | records |
| `unresolvable_index` | A property read *past* an `[i]` whose element type is unknown, e.g. `#{bean.attrs['k'].name}` on a `Map<String,Object>`. A trailing index resolves normally. | records | records |
| `not_in_call_graph` | Resolved to a method the call graph does not know. | aborts on a root-seeded graph | records |
| `not_seeded_for_traversal` | Resolved, but not among a root-seeded graph's seeds; the leaf edge is kept, the walk withheld. | aborts | records |

`#{bean.class}` and `#{bean.save(item)}` have their own codes precisely because the member
exists. If you add a cause, ask whether a person reading the message could act on it.

The metadata block:

```json
"unresolved_expressions": [
  {"file": "list.jsp", "expression": "#{row.name}",
   "reason_code": "unknown_bean", "reason": "unknown bean: row"}
],
"unresolved_counts": {"unknown_bean": 412, "no_such_member": 3, "checked": 1842},
"bean_count": 40,
"beans_reflected": 36,
"beans_read_from_class_file": 3,
"beans_unreadable": 1
```

`beans_read_from_class_file` counts beans that did not load (usually a supertype missing from
the classpath) but whose own class file was read; they still contribute the members they declare.
A member inherited from the missing supertype reports `unresolvable_class`, which keeps
`no_such_member` reserved for when the whole hierarchy was visible.

`--unresolved-output` writes the same list to its own file; the graph is byte-identical either
way:

```json
{
  "unresolved": [
    {"file": "admin/orders.jsp", "expression": "#{fooBean.bar}",
     "reason_code": "unknown_bean", "reason": "unknown bean: fooBean"}
  ],
  "metadata": {"total_occurrences": 34676, "unresolved_count": 22562}
}
```

Under either mode the page and EL nodes stay: an EL node with no method edge records that the view
binds something the graph cannot explain.

### How an expression is classified

`kind` depends only on the terminal method:

| Terminal | `kind` | What jspmap does |
|---|---|---|
| returns `void` | `action` | walks the call graph forward from it |
| named `get*` or `is*` | `value` | leaf edge only |
| anything else | `ambiguous` | both, and logs the ambiguity |

`#{bean.rows[0].delete}` is an action if `delete()` returns void. A ternary is `conditional`; each
branch carries its own `kind`, `terminal` and `reason_code` under `chain[].true_branch` /
`chain[].false_branch`.

### Method resolution

Bindings resolve against every method the call graph knows (`callees` keys and values,
`methodLines`, `seededFrom`), not just callers — getters are almost always leaves, absent from
`callees` keys. Signatures match on the declaring class and the no-arg member, so an inherited
getter resolves under the class that declares it and an overload with arguments is never grafted.

### Root-seeded call graphs

jspmap's entry points are discovered from EL, so it refuses to graft an action whose resolved
method is not in the graph's `seededFrom`, naming it, rather than walk a graph that cannot answer.
See [buildcg: what a rooted graph cannot do](buildcg.md#seededfrom--and-what-a-rooted-graph-cannot-do).
