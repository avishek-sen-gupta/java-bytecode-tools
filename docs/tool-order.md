# Tool Pipeline Order

Click any tool name to go to its full documentation.

```mermaid
flowchart LR
    classDef entry fill:#e0f2fe,stroke:#0369a1,color:#0f172a
    classDef view fill:#ecfccb,stroke:#4d7c0f,color:#1f2937
    classDef input fill:#f6f8fa,stroke:#6b7280,color:#111827

    cp([classpath]):::input
    src([Java source]):::input

    subgraph sootup["SootUp — bytecode"]
        dump[dump]:::entry
        buildcg[buildcg]:::entry
        cfgindex[cfg-index]:::entry
        cfgroot[cfg-root]:::entry
        calltree[calltree]:::entry
        xslice[xtrace-slice]:::entry
        sem[xtrace-semantic]:::entry
        enrich[xtrace-source-enrich]:::view
        flatpaths[xtrace-src-flat-paths]:::view
        cpview[calltree-print]:::view
        fpview[frames-print]:::view
        dotview[calltree-to-dot]:::view
        semdot[xtrace-semantic-to-dot]:::view
        validate[xtrace-validate]:::view
        ddgcfg[ddg-inter-cfg]:::entry
        ddgslice[ddg-slice]:::entry
        ddgfmt[ddg-format]:::view
        symtypes[symbol-types]:::entry
        repetition[call-target-repetition]:::entry
        astemit[ast-emit]:::view
    end

    subgraph javaparser["JavaParser / tree-sitter — source"]
        javasrccfg[java-src-cfg]:::entry
        cfgui[cfg-ui]:::view
    end

    cp --> dump
    cp --> buildcg
    cp --> cfgindex
    cp --> ddgcfg
    cp --> symtypes
    cp --> repetition

    buildcg --> calltree
    buildcg --> cfgindex
    buildcg --> cfgui

    cfgindex --> cfgroot
    cfgroot --> xslice

    xslice --> sem
    xslice --> flatpaths

    src --> flatpaths
    src --> javasrccfg
    src --> astemit
    calltree --> astemit

    sem --> semdot
    sem --> validate
    sem --> enrich

    calltree --> cpview
    calltree --> fpview
    calltree --> dotview
    calltree --> ddgcfg

    ddgcfg --> ddgslice
    ddgslice --> ddgfmt

    javasrccfg --> cfgui
```

## Tool Index

### Java CLI (`scripts/bytecode.sh … <subcommand>`)

| Subcommand | Documentation |
|---|---|
| `buildcg` | [tools/buildcg.md](tools/buildcg.md) |
| `dump` | [tools/dump.md](tools/dump.md) |
| `cfg-index` | [tools/cfg-index.md](tools/cfg-index.md) |
| `ddg-inter-cfg` | [tools/ddg-inter-cfg.md](tools/ddg-inter-cfg.md) |
| `ddg-slice` | [tools/ddg-slice.md](tools/ddg-slice.md) |
| `build-index` | [tools/build-index.md](tools/build-index.md) |
| `symbol-types` | [tools/symbol-types.md](tools/symbol-types.md) |
| `call-target-repetition` | [tools/call-target-repetition.md](tools/call-target-repetition.md) |

### Python (`uv --directory python run <tool>`)

#### CFG pipeline

| Tool | Documentation |
|---|---|
| `cfg-root` | [tools/cfg-root.md](tools/cfg-root.md) |
| `xtrace-slice` | [tools/xtrace-slice.md](tools/xtrace-slice.md) |
| `reaching-conditions` | [tools/reaching-conditions.md](tools/reaching-conditions.md) |
| `xtrace-semantic` | [tools/xtrace-semantic.md](tools/xtrace-semantic.md) |
| `xtrace-source-enrich` | [tools/xtrace-source-enrich.md](tools/xtrace-source-enrich.md) |
| `xtrace-src-flat-paths` | [tools/xtrace-src-flat-paths.md](tools/xtrace-src-flat-paths.md) |
| `xtrace-validate` | [tools/xtrace-validate.md](tools/xtrace-validate.md) |
| `xtrace-semantic-to-dot` | [tools/xtrace-semantic-to-dot.md](tools/xtrace-semantic-to-dot.md) |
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

### Other

| Tool | Documentation |
|---|---|
| `cfg-ui` (FastAPI web server) | [tools/cfg-ui.md](tools/cfg-ui.md) |
| `logging-agent` (JVM agent) | [tools/logging-agent.md](tools/logging-agent.md) |
