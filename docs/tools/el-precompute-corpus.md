# el-precompute-corpus — Build an EL map for every web app in a reactor

For each reactor JAR, finds its web app in the corpus, runs `bean-registry`, then `el-precompute`,
and writes one JSON EL map per app.

**Invocation:** `uv run --project python el-precompute-corpus --reactor-dir <dir> --corpus-root <dir> --out-dir <dir> [options]`

`JBT_HOME` must point at this repo's root. It runs `$JBT_HOME/python/.venv/bin/bean-registry` and
`$JBT_HOME/scripts/bytecode.sh`.

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--reactor-dir <dir>` | yes | Directory of compiled JARs (non-recursive). |
| `--corpus-root <dir>` | yes | Directory holding the source projects. Names in the jar-to-source map are resolved relative to it. |
| `--jar-to-source-map <file>` | yes | JSONL mapping each reactor JAR to the source projects it was built from. See [The jar-to-source map](#the-jar-to-source-map). |
| `--out-dir <dir>` | yes | Where the maps are written, as `<jar-stem>.json`. There is no default. |
| `--extra-cp <file>` | no | JSONL from [`extra-cp`](extra-cp.md). |
| `--platform-cp <jars>` | no | Colon-separated JARs appended to every app's classpath. See below. |
| `--extensions <patterns>` | no | Forwarded to `el-precompute`. Default `jsp,jspf,xhtml`. |
| `--workers <n>` | no | Parallel processes. Default 4. |

## The jar-to-source map

How a reactor JAR's filename relates to its source project is a fact about your build, so the tool
does not guess it. You supply it as a JSONL file with one row per JAR:

```json
{"jar": "orders-web.jar", "sources": ["orders-web", "orders-common"]}
```

| Field | Meaning |
|-------|---------|
| `jar` | The reactor JAR's filename, exactly as in `--reactor-dir`. |
| `sources` | Names of directories directly under `--corpus-root` that were compiled into it. A JAR built from several projects lists them all. |

Generate it however your layout allows — from a build manifest, from a naming convention, or by
hand. The tool only checks that each listed directory exists.

- **Several sources.** `WebContent/` and Java `src/` roots are searched across all of them, in the
  order listed.
- **Several web apps.** If more than one listed source has a `WebContent/WEB-INF/web.xml`, only the
  first (in listed order, then sorted path) is used; the others are ignored without a warning. Map a
  JAR to one web app.
- **Duplicate rows.** A JAR with more than one row stops the run, naming the JAR.
- **Rows without a `jar`.** These stop the run too.
- **Rows without `sources`.** A missing or empty `sources` is read as an empty list.

JARs that are not web apps — EJB or library JARs in the same reactor — need no row. They come out as
`NO_SOURCE`.

The map is a one-off input, not derived from the JAR: change it and delete the affected maps to
rebuild them (see [Skipping](#skipping)).

## `--platform-cp`: the application server's own JARs are required

Bean classes are loaded to read their properties, and loading fails without the JARs their
signatures mention. **You will need the application server's own API JARs** — for WebSphere
Application Server, those under its `plugins/` directory (JSF, Servlet, Portlet container, EJB) —
plus any third-party JARs the beans use that not every WAR bundles, and any shared component JAR
bundled in only some apps' `WEB-INF/lib`. Use absolute paths; `~` is not expanded inside quotes.

## Statuses

| Status | Meaning | Fails the run |
|--------|---------|---------------|
| `OK` | map written | |
| `SKIP` | map already exists | |
| `NO_SOURCE` | JAR absent from the map, or none of its mapped directories exist under `--corpus-root` | |
| `NO_WEB` | project has no `WebContent/WEB-INF/web.xml` | |
| `NO_BEANS` | `bean-registry` found nothing to register | |
| `FAIL_BEANS` | `bean-registry` failed | yes |
| `FAIL_EL` | `el-precompute` failed or wrote an unreadable map | yes |
| `FAIL_CP` | every bean class failed to load: the classpath is wrong | yes |
| `TIMEOUT` | `bean-registry` over 60 s or `el-precompute` over 120 s | yes |

Statuses other than the four quiet ones (`SKIP`, `NO_SOURCE`, `NO_WEB`, `NO_BEANS`) are logged per
app; a `Done: {...}` line gives the counts. The exit code is 1 if any status in the last four rows
occurred.

## Skipping

Like [`buildcg-corpus`](buildcg-corpus.md#skipping-and-when-to-use---force), an existing map is
skipped, and a map is only left in place when the run succeeded: it is written as `.partial` and
renamed on `OK`. There is no `--force`; **delete a map to rebuild it**, for example after changing
`extra-cp`, `--platform-cp` or the jar-to-source map.

## Reading `NO_SOURCE` with care

`NO_SOURCE` is quiet and does not fail the run, because a reactor legitimately holds JARs that are
not web apps. It therefore cannot tell "this JAR has no web app" from "the map is wrong". If every
JAR comes out `NO_SOURCE`, check the map and `--corpus-root`: the `Done: {...}` line is where it
shows. A mapped directory that does not exist is counted the same way as a JAR missing from the map.
