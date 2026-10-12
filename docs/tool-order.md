# Tool Pipeline Order

How the tools feed each other, then every tool in one index. Know the question but not the tool?
Start from [the recipes](recipes.md).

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

## Tool index

### Java CLI — `scripts/bytecode.sh [--prefix P]... <classpath> <subcommand>`

| Tool | Answers |
|---|---|
| [`buildcg`](tools/buildcg.md) | The whole-program (or root-seeded) call graph every other bytecode tool starts from |
| [`buildcg-to`](tools/buildcg-to.md) | A call graph of only the methods that can reach given targets — fast backward questions |
| [`dump`](tools/dump.md) | Every method of a class with its source line range |
| [`cfg-root`](tools/cfg-root.md) | The statement-level CFG of everything an entry point reaches |
| [`ddg-inter-cfg`](tools/ddg-inter-cfg.md) | The interprocedural data dependency graph over a call tree |
| [`ddg-slice`](tools/ddg-slice.md) | Everything one variable's value depends on, backward across methods |
| [`symbol-types`](tools/symbol-types.md) | Declared types, scopes and call-site signatures from source |
| [`call-target-repetition`](tools/call-target-repetition.md) | How much virtual call sites collapse onto one target (diagnostic) |
| `el-precompute` | Which class and method each JSF EL expression resolves to, by reflection; run per app by [`el-precompute-corpus`](tools/el-precompute-corpus.md) |

### Source CFG — `scripts/src-xcfg.sh`

| Tool | Answers |
|---|---|
| [`src-xcfg`](tools/src-xcfg.md) | A source-shaped interprocedural CFG from javac-attributed `.java` files |

### Python — `uv run --project python <tool>`

**Call graph and control flow**

| Tool | Answers |
|---|---|
| [`calltree`](tools/calltree.md) | Forward, backward or bidirectional call trees from a call graph |
| [`calltree-print`](tools/calltree-print.md) | A call tree as an ASCII tree |
| [`frames-print`](tools/frames-print.md) | Backward call chains as readable stack frames |
| [`calltree-to-dot`](tools/calltree-to-dot.md) | A call tree (or `jspmap` output) as DOT/SVG/PNG |
| [`xtrace-slice`](tools/xtrace-slice.md) | A `cfg-root` CFG cut down to the paths to a target, with callee bodies inlined |
| [`xtrace-semantic`](tools/xtrace-semantic.md) | A sliced CFG as semantic blocks ready for rendering |
| [`xtrace-validate`](tools/xtrace-validate.md) | Structural invariants of a semantic graph |
| [`xtrace-semantic-to-dot`](tools/xtrace-semantic-to-dot.md) | A semantic graph as DOT/SVG/PNG |
| [`xtrace-source-enrich`](tools/xtrace-source-enrich.md) | Semantic graph nodes annotated with their Java source text |
| [`xtrace-src-flat-paths`](tools/xtrace-src-flat-paths.md) | Every path through a sliced CFG as source lines with branch outcomes |
| [`xtrace-to-dot`](tools/xtrace-to-dot.md) | A raw `cfg-root` CFG as DOT/SVG/PNG, unsliced |
| [`src-xcfg-to-dot`](tools/src-xcfg-to-dot.md) | A `src-xcfg` graph as DOT |
| [`src-xcfg-webgl`](tools/src-xcfg-webgl.md) | A large `src-xcfg` graph as a self-contained WebGL page |

**Data flow**

| Tool | Answers |
|---|---|
| [`ddg-format`](tools/ddg-format.md) | A `ddg-slice` result as ASCII, DOT or SVG |
| [`reaching-conditions`](tools/reaching-conditions.md) | The branch conditions that must hold for a line to be reached |

**J2EE / JSP**

| Tool | Answers |
|---|---|
| [`jspmap`](tools/jspmap.md) | Which Java methods each JSP/JSF EL expression calls, as a call graph |
| [`page-map`](tools/page-map.md) | Which JSF views sit on which WebSphere Portal page |
| [`extra-cp`](tools/extra-cp.md) | The cross-module classpath each Java EE JAR needs |
| [`buildcg-corpus`](tools/buildcg-corpus.md) | One call graph per JAR in a reactor directory |
| [`el-precompute-corpus`](tools/el-precompute-corpus.md) | One EL resolution map per web app in a reactor |
| [`bean-registry`](j2ee-pipeline.md#bean-registry--the-short-path) | One bean-name → class registry from `web.xml`, Spring XML and `@ManagedBean` source |
| [`parse-web-xml`](j2ee-pipeline.md) | The config file paths a `web.xml` names |
| [`parse-faces-config`](j2ee-pipeline.md) | JSF managed beans from `faces-config.xml` |
| [`parse-jsf-navigation`](j2ee-pipeline.md) | JSF navigation rules from `faces-config.xml` |
| [`parse-spring-beans`](j2ee-pipeline.md) | Spring beans from an application-context XML |
| [`scan-getbean`](j2ee-pipeline.md) | Implicit `getBean()` dependencies in Spring bean source |
| [`merge-beans`](j2ee-pipeline.md) | Several bean registries merged into one |
| [`extract-http-invokers`](j2ee-pipeline.md) | The HttpInvoker proxies among Spring beans |
| [`parse-remoting-config`](j2ee-pipeline.md) | A `remoting-servlet.xml` URL → endpoint map |
| [`bridge-cross-war`](j2ee-pipeline.md) | HttpInvoker proxies joined to their server-side endpoints across WARs |

**Runtime traces** (from `logging-agent` output)

| Tool | Answers |
|---|---|
| [`trace-md`](tools/trace-md.md) | The raw agent trace as a collapsible Markdown/HTML outline |
| [`trace-walk`](tools/trace-walk.md) | Agent events grouped into one node per method invocation |
| [`trace-project`](tools/trace-project.md) | What each source construct decided: `if` arm, `switch` case, loop count |
| [`trace-fold`](tools/trace-fold.md) | Invocations signed and loop passes folded into runs |
| [`trace-narrate`](tools/trace-narrate.md) | The folded trace as indented pseudocode |

**Prolog**

| Tool | Answers |
|---|---|
| [`ast-emit`](tools/ast-emit.md) | Tree-sitter AST facts for the classes a call tree touches |
| [`prolog-emit`](tools/prolog-emit.md) | CFG, data-flow and AST as Prolog facts |
| [`prolog-runner`](tools/prolog-runner.md) | A pipeline of Prolog micro-passes over a fact base |

**Other**

| Tool | Answers |
|---|---|
| [`reindex`](tools/reindex.md) | A SCIP index for source trees (standalone) |
| `java-corpus-parse` | One tree-sitter JSON per `.java` file under a source root, mirroring the tree |

### Agents and libraries

| Tool | Answers |
|---|---|
| [`logging-agent`](tools/logging-agent.md) | What ran: a JVM agent logging lines, branches and SQL calls |
| [`per-test-jacoco`](tools/per-test-jacoco.md) | Coverage per test method, one JaCoCo `.exec` per test |
