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
| `--force` | no | Rebuild every web app's map even if its output exists. |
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
- **One web app.** Of all the sources, exactly one `WebContent/` holding `WEB-INF/web.xml` may
  exist, because `bean-registry` and `el-precompute` each take a single web root. A JAR is normally
  one web project plus library or EJB projects, which have no `web.xml`. If more than one is found,
  including a nested second copy inside one source, the JAR is `MULTIPLE_WEB`: it fails the run, the
  log names every candidate, and no map is written. Fix the map so the JAR lists sources holding one.
- **Duplicate rows.** A JAR with more than one row stops the run, naming the JAR.
- **Rows without a `jar`.** These stop the run too.
- **Rows without `sources`.** A missing or empty `sources` is read as an empty list.

A JAR with no row, a row with no sources, or a source that is not a directory under `--corpus-root`
gets a [warning](#warnings). This includes JARs that are not web apps, such as EJB or library JARs in
the same reactor, so expect one warning per such JAR unless you map it.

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
| `NOT_IN_MAP` | JAR has no row in the map | |
| `NO_SOURCE` | JAR's row has no sources, or none of its mapped directories exist under `--corpus-root` | |
| `NO_WEB` | project has no `WebContent/WEB-INF/web.xml` | |
| `MULTIPLE_WEB` | the JAR's sources hold more than one web app | yes |
| `NO_BEANS` | `bean-registry` found nothing to register | |
| `FAIL_BEANS` | `bean-registry` failed | yes |
| `FAIL_EL` | `el-precompute` failed or wrote an unreadable map | yes |
| `FAIL_CP` | every bean class failed to load: the classpath is wrong | yes |
| `TIMEOUT` | `bean-registry` over 60 s or `el-precompute` over 120 s | yes |

Statuses other than the five quiet ones (`SKIP`, `NOT_IN_MAP`, `NO_SOURCE`, `NO_WEB`, `NO_BEANS`) are
logged per app; a `Done: {...}` line gives the counts. The exit code is 1 if any status marked
"yes" in the last column occurred.

## Skipping

Like [`buildcg-corpus`](buildcg-corpus.md#skipping-and-when-to-use---force), an existing map is
skipped, and a map is only left in place when the run succeeded: it is written as `.partial` and
renamed on `OK`. A skip does not notice that its inputs changed, so pass `--force` to rebuild every
map after changing `extra-cp`, `--platform-cp` or the jar-to-source map; deleting one map rebuilds
just that app.

`--force` replaces an existing map only when the new run succeeds. If the forced run fails, the old
map stays in place, as in `buildcg-corpus`, so a failure is reported in the run's exit code, not by a
missing file.

## Warnings

Problems with the map are logged as `WARNING <message>`. Only the last row below fails the run. They
are collected per JAR and logged by the main process, so they appear even though the work runs in
subprocesses.

| Warning | Cause |
|---------|-------|
| `<jar> is not in the jar-to-source map` | No row for this JAR. Status `NOT_IN_MAP`. |
| `<jar> has no sources in the jar-to-source map` | The row has no `sources`, or an empty list. Status `NO_SOURCE`. |
| `<jar>: mapped source '<name>' does not exist under <corpus-root>` | One per missing directory. If other sources do exist, the JAR is still built from those. |
| `<jar> has N web apps (...); map it to sources holding exactly one` | Status `MULTIPLE_WEB`. This one also fails the run. |

A map that is stale or points at the wrong `--corpus-root` shows up as a warning for every JAR, and
as a `Done:` line with no `OK`.
