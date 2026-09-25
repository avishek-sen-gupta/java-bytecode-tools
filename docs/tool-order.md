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
        buildcgto[buildcg-to]:::entry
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
        xdot[xtrace-to-dot]:::view
        rc[reaching-conditions]:::entry
        validate[xtrace-validate]:::view
        ddgcfg[ddg-inter-cfg]:::entry
        ddgslice[ddg-slice]:::entry
        ddgfmt[ddg-format]:::view
        symtypes[symbol-types]:::entry
        repetition[call-target-repetition]:::entry
        astemit[ast-emit]:::view
    end

    subgraph javac["javac — source"]
        srcxcfg[src-xcfg]:::entry
        srcxcfgdot[src-xcfg-to-dot]:::view
        srcxcfgwebgl[src-xcfg-webgl]:::view
        flowexplain[flow-explain]:::view
        flownarrate[flow-narrate]:::entry
    end

    subgraph j2ee["J2EE / JSP"]
        beanreg[bean-registry]:::entry
        jspmap[jspmap]:::entry
    end

    subgraph runtime["Runtime trace — logging-agent"]
        agent[logging-agent]:::entry
        tracemd[trace-md]:::view
        tracewalk[trace-walk]:::entry
        traceproject[trace-project]:::entry
        tracefold[trace-fold]:::entry
        tracenarrate[trace-narrate]:::view
    end

    subgraph prolog["Prolog / inference"]
        prologemit[prolog-emit]:::entry
        prologrun[prolog-runner]:::view
    end

    cp --> dump
    cp --> buildcg
    cp --> buildcgto
    cp --> cfgroot
    cp --> ddgcfg
    cp --> symtypes
    cp --> repetition

    buildcg --> calltree
    buildcg --> cfgroot
    buildcgto --> calltree

    cfgroot --> xslice

    xslice --> sem
    xslice --> flatpaths

    src --> flatpaths
    src --> srcxcfg
    cp --> srcxcfg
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

    srcxcfg --> srcxcfgdot
    srcxcfg --> srcxcfgwebgl
    srcxcfg --> flowexplain
    srcxcfg --> flownarrate
    flownarrate --> flowexplain

    cfgroot --> xdot
    cfgroot -->|ir sidecar| rc
    xslice --> rc

    src --> beanreg
    buildcg --> jspmap
    beanreg --> jspmap
    jspmap --> cpview
    jspmap --> dotview

    agent --> tracemd
    agent --> tracewalk
    tracewalk --> traceproject
    traceproject --> tracefold
    tracefold --> tracenarrate
    src --> traceproject

    xslice --> prologemit
    ddgcfg --> prologemit
    astemit --> prologemit
    prologemit --> prologrun
```

## Tool Index

### Java CLI (`scripts/bytecode.sh … <subcommand>`)

| Subcommand | Documentation |
|---|---|
| `buildcg` | [tools/buildcg.md](tools/buildcg.md) |
| `buildcg-to` | [tools/buildcg-to.md](tools/buildcg-to.md) |
| `dump` | [tools/dump.md](tools/dump.md) |
| `cfg-root` | [tools/cfg-root.md](tools/cfg-root.md) |
| `ddg-inter-cfg` | [tools/ddg-inter-cfg.md](tools/ddg-inter-cfg.md) |
| `ddg-slice` | [tools/ddg-slice.md](tools/ddg-slice.md) |
| `symbol-types` | [tools/symbol-types.md](tools/symbol-types.md) |
| `call-target-repetition` | [tools/call-target-repetition.md](tools/call-target-repetition.md) |

### Python (`uv run --project python <tool>`)

#### CFG pipeline

`cfg-root` is a Java CLI subcommand (see the table above) — the tools below consume its output.

| Tool | Documentation |
|---|---|
| `xtrace-slice` | [tools/xtrace-slice.md](tools/xtrace-slice.md) |
| `reaching-conditions` | [tools/reaching-conditions.md](tools/reaching-conditions.md) |
| `xtrace-semantic` | [tools/xtrace-semantic.md](tools/xtrace-semantic.md) |
| `xtrace-source-enrich` | [tools/xtrace-source-enrich.md](tools/xtrace-source-enrich.md) |
| `xtrace-src-flat-paths` | [tools/xtrace-src-flat-paths.md](tools/xtrace-src-flat-paths.md) |
| `xtrace-validate` | [tools/xtrace-validate.md](tools/xtrace-validate.md) |
| `xtrace-semantic-to-dot` | [tools/xtrace-semantic-to-dot.md](tools/xtrace-semantic-to-dot.md) |
| `xtrace-to-dot` | [tools/xtrace-to-dot.md](tools/xtrace-to-dot.md) |
| `src-xcfg` | [tools/src-xcfg.md](tools/src-xcfg.md) |
| `src-xcfg-to-dot` | [tools/src-xcfg-to-dot.md](tools/src-xcfg-to-dot.md) |
| `src-xcfg-webgl` | [tools/src-xcfg-webgl.md](tools/src-xcfg-webgl.md) |
| `flow-explain` | [tools/flow-explain.md](tools/flow-explain.md) |
| `flow-narrate` | [tools/flow-narrate.md](tools/flow-narrate.md) |

#### Call tree

| Tool | Documentation |
|---|---|
| `calltree` | [tools/calltree.md](tools/calltree.md) |
| `calltree-print` | [tools/calltree-print.md](tools/calltree-print.md) |
| `calltree-to-dot` | [tools/calltree-to-dot.md](tools/calltree-to-dot.md) |
| `frames-print` | [tools/frames-print.md](tools/frames-print.md) |

#### Runtime trace (`logging-agent` output)

`trace-md` reads the agent's NDJSON directly; the other four are a pipeline, each consuming the one above it.

| Tool | Documentation |
|---|---|
| `trace-md` | [tools/trace-md.md](tools/trace-md.md) |
| `trace-walk` | [tools/trace-walk.md](tools/trace-walk.md) |
| `trace-project` | [tools/trace-project.md](tools/trace-project.md) |
| `trace-fold` | [tools/trace-fold.md](tools/trace-fold.md) |
| `trace-narrate` | [tools/trace-narrate.md](tools/trace-narrate.md) |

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
| `bean-registry`, `parse-faces-config`, `parse-jsf-navigation`, `parse-spring-beans`, `extract-http-invokers`, `parse-remoting-config`, `bridge-cross-war`, `scan-getbean`, `merge-beans`, `parse-web-xml`, `jspmap` | [tools/jspmap.md](tools/jspmap.md) |

### Other

| Tool | Documentation |
|---|---|
| `logging-agent` (JVM agent) | [tools/logging-agent.md](tools/logging-agent.md) |
| `reindex` (SCIP index; not part of any pipeline) | [tools/reindex.md](tools/reindex.md) |
