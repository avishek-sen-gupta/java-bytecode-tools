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
| `--corpus-root <dir>` | yes | Directory holding the source projects. |
| `--out-dir <dir>` | yes | Where the maps are written. There is no default. |
| `--extra-cp <file>` | no | JSONL from [`extra-cp`](extra-cp.md). |
| `--platform-cp <jars>` | no | Colon-separated JARs appended to every app's classpath. See below. |
| `--extensions <patterns>` | no | Forwarded to `el-precompute`. Default `jsp,jspf,xhtml`. |
| `--workers <n>` | no | Parallel processes. Default 4. |

## Naming it relies on

Reactor JARs are named `<project>-<hash>_masked--<module>-1.0.jar`. The source project is the first
directory in `--corpus-root`, in sorted order, named `<project>@<hash>_masked*`; the map is
`<out-dir>/<project>@<hash>_masked.json`. The web app is the first `WebContent/` under it that
contains `WEB-INF/web.xml`.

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
| `NO_SOURCE` | no project directory for this JAR | |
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
`extra-cp` or `--platform-cp`.
