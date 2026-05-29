# Tool Pipeline Order

This diagram shows how all tools connect. Artifact nodes (cylinders) are the JSON/file outputs; tool nodes (rectangles) are the commands.

Click any tool name to go to its full documentation.

```mermaid
flowchart LR
    classDef artifact fill:#f6f8fa,stroke:#6b7280,color:#111827
    classDef entry fill:#e0f2fe,stroke:#0369a1,color:#0f172a
    classDef view fill:#ecfccb,stroke:#4d7c0f,color:#1f2937

    subgraph inputs["Inputs"]
        cp[(classpath)]:::artifact
        src[(Java source)]:::artifact
    end

    dump[dump]:::entry
    buildcg[buildcg]:::entry
    cfgindex[cfg-index]:::entry
    cfgroot[cfg-root]:::entry

    ranges[(method ranges JSON)]:::artifact
    cg[(call graph JSON)]:::artifact
    cfgindexout[(cfg-index JSON<br/>refIndex)]:::artifact
    trace[(trace envelope JSON<br/>trace + refIndex)]:::artifact
    flat[(flat graph JSON<br/>nodes + calls + metadata)]:::artifact
    semantic[(semantic graph JSON)]:::artifact

    calltree[calltree]:::entry

    xslice[xtrace-slice]:::entry
    sem[ftrace-semantic]:::entry

    cpview[calltree-print]:::view
    fpview[frames-print]:::view
    dotview[calltree-to-dot]:::view
    semdot[ftrace-semantic-to-dot]:::view
    validate[ftrace-validate]:::view

    cp --> dump
    cp --> buildcg
    cp --> cfgindex

    dump --> ranges
    buildcg --> cg
    cg --> calltree
    cg --> cfgindex

    cfgindex --> cfgindexout
    cfgindexout --> cfgroot
    cfgroot --> trace
    trace --> xslice
    xslice --> sliced[(sliced trace JSON)]:::artifact
    sliced --> sem
    sem --> semantic
    semantic --> semdot
    semantic --> validate

    flatpaths[ftrace-src-flat-paths]:::view
    flatpathsjson[(flat paths JSON<br/>steps + branchOutcome)]:::artifact

    xslice --> flatpaths
    src --> flatpaths
    flatpaths --> flatpathsjson

    calltree --> flat
    flat --> cpview
    flat --> fpview
    flat --> dotview

    ddgcfg[ddg-inter-cfg]:::entry
    ddgslice[ddg-slice]:::entry
    ddgartifact[(ddg-inter-cfg artifact JSON<br/>ddgs + nodes + calls)]:::artifact
    sliceresult[(slice JSON<br/>seed + nodes + edges)]:::artifact
    ddgfmt[ddg-format]:::view

    cp --> ddgcfg
    cp --> ddgslice
    flat --> ddgcfg
    ddgcfg --> ddgartifact
    ddgartifact --> ddgslice
    ddgslice --> sliceresult
    sliceresult --> ddgfmt

    symtypes[symbol-types]:::entry
    symbolsjson[(symbols JSON<br/>methods + symbols + calls)]:::artifact

    src --> symtypes
    symtypes --> symbolsjson

    astemit[ast-emit]:::entry
    astjson[(AST JSON)]:::artifact
    prologemit[prolog-emit]:::entry
    plfacts[(facts.pl)]:::artifact
    prologrunner[prolog-runner]:::entry
    transformedpl[(transformed facts.pl)]:::artifact
    swipl[swipl]:::view

    src --> astemit
    flat --> astemit
    astemit --> astjson
    sliced --> prologemit
    ddgartifact --> prologemit
    astjson --> prologemit
    prologemit --> plfacts
    plfacts --> prologrunner
    prologrunner --> transformedpl
    transformedpl --> swipl
```

## Tool Index

### Java CLI (`scripts/bytecode.sh … <subcommand>`)

| Subcommand | Documentation |
|---|---|
| `buildcg` | [tools/buildcg.md](tools/buildcg.md) |
| `dump` | [tools/dump.md](tools/dump.md) |
| `cfg-index` | [tools/cfg-index.md](tools/cfg-index.md) |
| `reaching-conditions` | [tools/reaching-conditions.md](tools/reaching-conditions.md) |
| `ddg-inter-cfg` | [tools/ddg-inter-cfg.md](tools/ddg-inter-cfg.md) |
| `ddg-slice` | [tools/ddg-slice.md](tools/ddg-slice.md) |
| `build-index` | [tools/build-index.md](tools/build-index.md) |
| `symbol-types` | [tools/symbol-types.md](tools/symbol-types.md) |

### Python (`uv --directory python run <tool>`)

#### CFG pipeline

| Tool | Documentation |
|---|---|
| `cfg-root` | [tools/cfg-root.md](tools/cfg-root.md) |
| `xtrace-slice` | [tools/xtrace-slice.md](tools/xtrace-slice.md) |
| `ftrace-semantic` | [tools/ftrace-semantic.md](tools/ftrace-semantic.md) |
| `ftrace-source-enrich` | [tools/ftrace-source-enrich.md](tools/ftrace-source-enrich.md) |
| `ftrace-src-flat-paths` | [tools/ftrace-src-flat-paths.md](tools/ftrace-src-flat-paths.md) |
| `ftrace-validate` | [tools/ftrace-validate.md](tools/ftrace-validate.md) |
| `ftrace-semantic-to-dot` | [tools/ftrace-semantic-to-dot.md](tools/ftrace-semantic-to-dot.md) |
| `java-src-cfg` | [tools/java-src-cfg.md](tools/java-src-cfg.md) |

#### Call tree

| Tool | Documentation |
|---|---|
| `calltree` | [tools/calltree.md](tools/calltree.md) |
| `calltree-print` | [tools/calltree-print.md](tools/calltree-print.md) |
| `calltree-to-dot` | [tools/calltree-to-dot.md](tools/calltree-to-dot.md) |
| `frames-print` | [tools/frames-print.md](tools/frames-print.md) |

#### DDG (data dependency)

| Tool | Documentation |
|---|---|
| `ddg-format` | [tools/ddg-format.md](tools/ddg-format.md) |

#### Prolog / inference

| Tool | Documentation |
|---|---|
| `ast-emit` | [tools/ast-emit.md](tools/ast-emit.md) |
| `prolog-emit` | [tools/prolog-emit.md](tools/prolog-emit.md) |
| `prolog-runner` | [tools/prolog-runner.md](tools/prolog-runner.md) |

#### J2EE / JSP

| Tool | Documentation |
|---|---|
| `parse-faces-config`, `parse-jsf-navigation`, `parse-spring-beans`, `extract-http-invokers`, `parse-remoting-config`, `bridge-cross-war`, `scan-getbean`, `merge-beans`, `parse-web-xml`, `jspmap` | [tools/jspmap.md](tools/jspmap.md) |

#### DuckDB index

| Tool | Documentation |
|---|---|
| `build-index-db`, `index-sanity-check`, `db-fw-calltree`, `compare-calltrees` | [tools/build-index-db.md](tools/build-index-db.md) |

#### Utilities

| Tool | Documentation |
|---|---|
| `jacoco-coverage` | [tools/jacoco-coverage.md](tools/jacoco-coverage.md) |

### Other

| Tool | Documentation |
|---|---|
| `cfg-ui` (FastAPI web server) | [tools/cfg-ui.md](tools/cfg-ui.md) |
| `logging-agent` (JVM agent) | [tools/logging-agent.md](tools/logging-agent.md) |
| `trace-agent` (JVM agent) | [tools/trace-agent.md](tools/trace-agent.md) |
