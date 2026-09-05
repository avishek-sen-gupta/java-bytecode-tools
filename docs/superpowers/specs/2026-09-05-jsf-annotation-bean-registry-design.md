# JSF annotation-declared managed beans in the bean registry

Date: 2026-09-05

## Problem

`bean-registry` learns managed beans from two places: `faces-config.xml` (via
`JsfBeanResolver`) and Spring XML contexts (via `SpringBeanResolver`). JSF 2 also lets a
bean declare itself with `@ManagedBean(name = "…")`, and nothing in
java-bytecode-tools reads that annotation. Beans declared only that way are absent from
every registry the tool emits, so `jspmap` cannot resolve any EL expression rooted at
one.

The absence is silent. `jspmap.py` grafts a binding like this:

```python
bean = bean_map.get(action.bean_name)
...
if bean is None or not action.member:
    return
```

A missing bean returns before any node, any edge, and any diagnostic.
`_assert_resolvable_on_seeded`, which populates `metadata.unresolved_actions`, only runs
when the bean *was* found. So an unregistered bean's bindings vanish without appearing in
any count.

### Measured scale

Against the DEMO corpus at `<corpus>`,
using `scope/apps.json` from `<trace-pipeline-output>` for per-application source roots:

| | |
|---|---|
| files carrying `@ManagedBean` | 363 |
| distinct explicit bean names | 290 |
| annotated bean names, summed per application | 362 |
| of those, absent from the emitted registry | 330 |
| applications affected | 42 |

Re-parsing every application's views with `jsp_parser.parse_jsps` and diffing the bean
names against the emitted `views/<app>.beans.json`:

```
EL actions parsed:      34,676
silently dropped:       22,562   (65%)
  annotated bean:       10,321
  loop-var alias:       10,321
  unknown:               1,920
```

`demoapp` is representative: `jspmap` logs "2 of 883 EL action(s) did
not resolve", while 682 were dropped without a trace — 375 of them rooted at an annotated
bean.

The three buckets are different problems. Annotated beans are what this change fixes.
Loop-var aliases (`#{varschedDetails.apptDate}`, where `varschedDetails` is a
`<p:dataTable var="…">` alias) are not beans and never will be. The 1,920 unknowns —
`sno`, `tag`, and similar — are the genuinely interesting residue.

## Scope

`@ManagedBean` only.

CDI `@Named` is out. A corpus grep returns 97 hits, but 80 of those are
`@NamedQuery`/`@NamedQueries`/`@NamedEvent`. The 17 real `@Named` declarations are all in
`ws*` and `eb*` projects, which have no views.

Spring stereotype annotations (`@Component`, `@Service`, `@Repository`) are out: zero
occurrences in the corpus.

## Design

### 1. `BeanResolver` protocol takes its input at construction

`protocols.py`:

```python
class BeanResolver(Protocol):
    def resolve(self) -> dict[str, BeanInfo]: ...
```

Implementors:

- `JsfBeanResolver(faces_config: Path)`
- `SpringBeanResolver(configs: list[Path])`
- `AnnotationBeanResolver(source_roots: list[Path])` — new

The current signature is `resolve(self, config_path: Path)`, which forces a
`# type: ignore[arg-type]` at `bean_registry.py:107-114`, plus a `for sc in all_spring`
loop because one call takes one config. Constructor injection moves "does this resolver
have an input" to the call site, where the answer is known, drops the `type: ignore`, and
lets `SpringBeanResolver` absorb its own loop.

What it does not drop is the `isinstance(faces_config_path, Path)` guard and the
`Path | str` annotation behind it. That union is `parse_web_xml`'s shape, not this call
site's: `WebXmlConfig.faces_config` is `Path | str` because `_resolve_faces_config` returns
`""` for a faces-config that web.xml does not name or that does not exist. Narrowing it to
`Path | None` is a change to that parser's contract and to every caller of it, so it is not
part of this design; the guard stays, reading the sentinel `parse_web_xml` documents.

The three resolvers no longer share a parameter type, which is the point: a resolver
reading XML and a resolver walking source trees have nothing in common but their output.

### 2. `AnnotationBeanResolver`

New module `org/mojo/tools/j2ee/jspmap/annotation_bean_map.py`.

tree-sitter Java, following `scan_getbean.py` — that module is the precedent for source
analysis in this repo, and its docstring states the rule it follows: "No regex is used for
source analysis."

For every `*.java` under the given roots:

1. Find class declarations carrying a `@ManagedBean` annotation.
2. Bean name: the `name = "…"` argument. All 363 `@ManagedBean` annotations in the corpus
   carry one, so the default is for the next corpus rather than this one: when the argument
   is absent, the name is the simple class name put through
   `java.beans.Introspector.decapitalize`, which is what JSF calls. Its one irregularity is
   the one that matters here — a name whose first two characters are both upper case comes
   back unchanged, so `XYValidation` would keep its `B`.

   Some of those explicit names are themselves `demo…`, decapitalized wrongly by whoever
   wrote them. JSF honours an explicit name verbatim and so does this scan; a view in those
   applications binds the misspelt name or nothing.
3. FQCN: the file's `package` declaration plus the class name.
4. Scope: from a sibling `@RequestScoped` / `@SessionScoped` / `@ViewScoped` /
   `@ApplicationScoped` / `@NoneScoped` / `@CustomScoped` annotation, defaulting to
   `request`, which is the JSF 2 default.

Source, not bytecode. `@ManagedBean` is `RUNTIME`-retained so a bytecode scan is
possible, but there is no class-file reader on the Python side, so it would mean a new
Java subcommand and a process hop. What it would buy — beans annotated inside a jar —
was measured: of 549 `WEB-INF/lib` jars in the corpus, exactly one
(`VendorComponent.jar`, appearing in 7 applications) carries an annotated bean,
`demo.UploadBean`. Its default name
`uploadBean` appears in zero views, and no source copy exists in the corpus.
The advantage is empty.

The other reason for source: `scope/apps.json` already records each application's
`module_dirs`, so per-application attribution is exact. The corresponding classpath,
`scope/<app>.cp`, is the corpus-wide analysis classpath — 1,477 entries for every
application — so a bytecode scan over it would attribute every application's beans to
every application.

### 3. `bean_registry` wiring

New argument `--source-roots`, comma-separated, alongside `--web-xml` and
`--spring-configs`.

Precedence becomes data rather than the argument order of a dict union:

```python
_PRIORITY = {"jsf": 0, "jsf-annotation": 1, "spring": 2}
```

`jsf` first keeps `faces-config.xml` authoritative, which is the JSF 2 rule: an XML
`<managed-bean>` entry overrides the annotation on the same name. 32 of the 362 annotated
names are already in their application's registry, so they are the ones this ordering
decides.

Consequential edits, all in `bean_registry.py`, which hardcodes exactly two sources in
four places:

| line | now | after |
|---|---|---|
| 14-19 | `merge_beans(jsf, spring)` returning `{**spring, **jsf}` | takes `list[tuple[str, dict[str, BeanInfo]]]`, resolves by `_PRIORITY` |
| 37 | `"source": "jsf" if name in jsf_beans else "spring"` | per-bean lookup from the winning source |
| 58-59 | `jsf_count`, `spring_count` | `counts`, an object keyed by source name |
| 116 | `set(jsf_beans) & set(spring_beans)` | pairwise across all sources |

`collisions` entries gain the sources involved and the winner, since with three sources
the name alone no longer says what happened.

One semantic change. `bean_registry` currently exits 1 with "no JSF or Spring configs
found" (lines 100-105) when neither input yielded a config; `trace_pipeline.views` catches that
exit code and writes an empty registry in its place. The condition becomes "no inputs of
any kind, including source roots". This does not change behaviour on the current corpus:
all 28 applications taking that fallback today have zero `@ManagedBean` in their module
directories. It matters for correctness of the contract, not for any present result.

That outcome also gets its own exit status, `NOTHING_TO_REGISTER = 3`, because "there was
nothing to register" and "this tool crashed" cannot share one. Every other failure keeps
exiting 1 — a truncated `faces-config.xml` raises `ParseError` — and `trace_pipeline.views`
substitutes an empty registry only on 3, so a crash is no longer reported to the operator
as an application without managed beans.

### 4. `jspmap` writes what it could not resolve

New argument `--unresolved-output`. At the `bean is None` return
(`jspmap.py:206-209`), record the binding:

```json
{
  "unresolved": [
    {
      "jsp": "/XYRegistrationView.xhtml",
      "el": "#{varschedDetails.apptDate}",
      "bean_name": "varschedDetails"
    }
  ],
  "metadata": {
    "total_el_actions": 883,
    "unresolved_count": 682
  }
}
```

A flat list, no classification. Loop-var aliases and genuine misses sit in the same file;
telling them apart is a consumer's job, and `var="…"` is not something `jsp_parser`
collects today.

Without the argument, `jspmap` behaves as it does now. This is the only way to see
whether the registry change worked, and the only inventory of what is still missing.

### 5. `trace_pipeline.views`

`registry_command` gains `--source-roots`, joined from the scope record's `module_dirs`.
`views.py:run` already receives that record, so nothing new needs reading.

`jspmap_command` gains `--unresolved-output`, pointing at
`views/<app>.unresolved-el.json`.

`empty_registry` (`views.py:53-73`) mirrors `bean_registry`'s metadata shape, so its
`jsf_count`/`spring_count` become the same `counts` object.

## Testing

`AnnotationBeanResolver` gets unit tests over fixture sources, one per rule that can be
got wrong: explicit `name`, absent `name` with arguments present, no arguments at all,
each scope annotation, missing scope annotation, package-qualified FQCN, a nested class,
and a file with `@ManagedBean` in a comment or string.

`bean_registry` gets tests for precedence: a name in faces-config and an annotation
resolves to the faces-config FQCN with `source: "jsf"`; a name only annotated resolves
with `source: "jsf-annotation"`; a three-way collision reports all three sources and the
winner.

`jspmap` gets a test that an EL expression rooted at an unknown bean appears in the
unresolved output and produces no edge, and that omitting `--unresolved-output` leaves
behaviour unchanged.

Corpus-level check after the re-run, on `demoapp`: the 375 bindings
rooted at `XYOrderMasterMB`, `XYEnquiry` and `XYRecordBean` resolve, and
`#{XYOrderMasterMB.XYZ12Dto.FLD}` in `XYRegistrationView.xhtml` reaches
`demo.app.managedBean.XYOrderMasterMB` — which is what
`XYRegistrationView.java:121` does at runtime via
`getManagedBean("XYOrderMasterMB")`.

## Re-run scope

From the stage table in `<trace-pipeline>/README.md`, only two stages read beans:

```
3 views            scope/apps.json + cg/<app>.json  ──> views/<app>.{beans,views}.json
4 join-el-methods  views/*.views.json + ddg/*.cics.json ──> map/<app>.json
  aggregate        ddg/* map/* entry/*              ──> corpus-map.json
```

Untouched: `gen-scope`; `buildcg`, since the call graph is an *input* to `views`;
`cics-program-resolve` and its ~80 MB DDG; `join-non-el-methods`, which needs the call
graph and the CICS map but not views.

```
uv run views && uv run join-el-methods
uv run cics-path-corpus-aggregate && uv run cics-path-corpus-aggregate-report --markdown
```

Both stages are console scripts taking application ids, so `cics-path-corpus` is not
needed — which is what keeps the DDG out of it, since that driver skips on `<app>.done`
and clearing those would force a full rebuild.

Cost: `views` timed at 2.2s on the largest application, 82 applications have view maps,
so roughly three minutes. The joins and the aggregate are seconds.

## Out of scope

- Classifying unresolved bindings by cause. The 10,321 loop-var aliases and 1,920
  unknowns are worth separating, but that is a `jsp_parser` change — collecting
  `var=`/`varStatus=` attributes — and a separate piece of work.
- CDI `@Named` and Spring stereotype annotations.
- Bytecode-based annotation scanning.
- Beans annotated inside jars.
- EAR-level and WebSphere shared-library visibility. A bean packaged outside the WAR
  could in principle be visible to it; the one jar-carried annotated bean in the corpus is
  bound by no view, so this is not currently observable.
