# Bytecode Analysis API Server

HTTP server that loads SootUp once at startup and exposes bytecode analysis as JSON endpoints.
All endpoints accept and return `application/json`.

---

## Starting the Server

```bash
# Build
cd java && mvn package -pl bytecode-api -am -DskipTests -q

# Run
java -jar java/bytecode-api/target/bytecode-api-1.0-SNAPSHOT.jar \
  --classpath <paths> \
  [--prefix <pkg>] \
  [--port 8080]
```

| Flag | Required | Description |
|---|---|---|
| `--classpath` | yes | Colon-separated paths to compiled `.class` directories or JARs |
| `--prefix` | no | Only treat classes whose FQCN starts with this as "project classes". Keeps analyses from traversing library internals. Empty string = all classes. |
| `--port` | no | HTTP port (default: `8080`) |

---

## Error responses

All errors return JSON:

```json
{ "error": "<message>" }
```

| Condition | Status |
|---|---|
| Missing required field | 400 |
| Class or method not found | 404 |
| Analysis failure | 500 |

---

## Endpoints

### `POST /ftrace`

Forward interprocedural trace from an entry point. Produces a recursive MethodCFG tree with
block-level CFG, branch conditions, and call sites. Optional intra- or inter-slice and ref
expansion.

**Request fields:**

| Field | Type | Required | Description |
|---|---|---|---|
| `from_class` | string | yes | Fully-qualified class name |
| `from_method` | string | one of | Simple method name (alternative to `from_line`) |
| `from_line` | int | one of | Source line identifying the entry method |
| `to_class` | string | no | Inter-slice: extract subtree rooted at first node matching this class. |
| `to_line` | int | no | Intra-slice: trim the target method's CFG to blocks up to this line. Without `to_class`, trims the entry method (requires `from_line` for range start). With `to_class`, trims that class's method from its first block to `to_line`. |
| `expand_refs` | bool | no | Inline all `ref: true` nodes from `refIndex`. Response `refIndex` will be empty. Default: `false`. |

**Response:**

```json
{
  "trace": {
    "class": "com.example.OrderService",
    "method": "processOrder",
    "methodSignature": "<com.example.OrderService: java.lang.String processOrder(int)>",
    "lineStart": 18,
    "lineEnd": 30,
    "blocks": [ { "id": "B0", "stmts": [...], "branchCondition": "..." } ],
    "edges": [ { "fromBlock": "B0", "toBlock": "B1", "label": "T" } ],
    "traps": [ { "handler": "B3", "type": "java.lang.RuntimeException", ... } ],
    "children": [
      { "class": "...", "method": "...", "methodSignature": "...", "ref": true }
    ]
  },
  "refIndex": {
    "<sig>": { /* full MethodCFG, same shape as trace */ }
  }
}
```

`refIndex` holds the full CFG bodies of all callees referenced in the tree as `ref: true` leaf
nodes. Pass `expand_refs: true` to inline them (refIndex will then be empty).

**Examples:**

```bash
# Trace from method name
curl -X POST http://localhost:8080/ftrace \
  -H 'Content-Type: application/json' \
  -d '{"from_class":"com.example.OrderService","from_method":"processOrder"}'

# Trace from line number
curl -X POST http://localhost:8080/ftrace \
  -H 'Content-Type: application/json' \
  -d '{"from_class":"com.example.OrderService","from_line":18}'

# Intra-slice: only blocks covering lines 18–24
curl -X POST http://localhost:8080/ftrace \
  -H 'Content-Type: application/json' \
  -d '{"from_class":"com.example.OrderService","from_line":18,"to_line":24}'

# Inter-slice: subtree rooted at PaymentService
curl -X POST http://localhost:8080/ftrace \
  -H 'Content-Type: application/json' \
  -d '{"from_class":"com.example.OrderService","from_method":"processOrder","to_class":"com.example.PaymentService"}'

# Inter+intra-slice: subtree at PaymentService, trimmed to line 45 within it
curl -X POST http://localhost:8080/ftrace \
  -H 'Content-Type: application/json' \
  -d '{"from_class":"com.example.OrderService","from_method":"processOrder","to_class":"com.example.PaymentService","to_line":45}'

# Expand refs inline
curl -X POST http://localhost:8080/ftrace \
  -H 'Content-Type: application/json' \
  -d '{"from_class":"com.example.OrderService","from_method":"processOrder","expand_refs":true}'
```

---

### `POST /fw-calltree`

Forward call topology from an entry method. Returns a flat graph of nodes and call edges
(no CFG bodies), equivalent to the `fw-calltree` CLI tool.

**Request fields:**

| Field | Type | Required | Description |
|---|---|---|---|
| `from_class` | string | yes | Fully-qualified class name |
| `from_method` | string | yes | Simple method name |
| `patterns` | string[] | no | Regex strings (OR'd). Only traverse callees whose signature matches. Default: all. |
| `max_depth` | int | no | Maximum recursion depth. `0` = unlimited. Default: `0`. |

**Response:**

```json
{
  "nodes": {
    "<sig>": {
      "node_type": "java_method",
      "class": "com.example.OrderService",
      "method": "processOrder",
      "methodSignature": "<com.example.OrderService: java.lang.String processOrder(int)>",
      "lineStart": 18,
      "lineEnd": 30,
      "sourceLineCount": 13
    }
  },
  "calls": [
    {
      "from": "<caller sig>",
      "to": "<callee sig>",
      "callSiteLine": 22,
      "edge_info": {}
    }
  ],
  "metadata": {
    "tool": "calltree",
    "entryClass": "com.example.OrderService",
    "entryMethod": "processOrder",
    "root": "<com.example.OrderService: java.lang.String processOrder(int)>"
  }
}
```

**Example:**

```bash
curl -X POST http://localhost:8080/fw-calltree \
  -H 'Content-Type: application/json' \
  -d '{
    "from_class": "com.example.OrderService",
    "from_method": "processOrder",
    "patterns": ["com\\.example\\..*"],
    "max_depth": 3
  }'
```

---

### `POST /rev-calltree`

Reverse call chains leading to a target method. Scans all project classes on-demand to find
callers. Returns a flat graph of nodes and edges representing the call chains.

**Request fields:**

| Field | Type | Required | Description |
|---|---|---|---|
| `to_class` | string | yes | Target class FQCN |
| `to_method` | string | yes | Target method simple name |
| `from_class` | string | no | Optional stop class |
| `from_line` | int | no | Optional stop line |
| `max_depth` | int | no | Max BFS hops backward. `0` = unlimited. Default: `0`. |
| `max_chains` | int | no | Max call chains to return. `0` = unlimited. Default: `0`. |

**Response:** same shape as `/fw-calltree` (`nodes`, `calls`, `metadata`), with `metadata.tool = "rev-calltree"`.

**Example:**

```bash
curl -X POST http://localhost:8080/rev-calltree \
  -H 'Content-Type: application/json' \
  -d '{
    "to_class": "com.example.PaymentService",
    "to_method": "charge",
    "max_depth": 5,
    "max_chains": 20
  }'
```

---

### `POST /ddg-var`

Interprocedural data-dependency slice for a local variable. Internally builds the forward call
tree, constructs the inter-procedural DDG, then slices by the seed variable — equivalent to
piping `fw-calltree` → `ddg-inter-cfg` → `ddg-slice`.

**Request fields:**

| Field | Type | Required | Description |
|---|---|---|---|
| `entry_class` | string | yes | Entry point class FQCN |
| `entry_method` | string | yes | Entry point method simple name |
| `seed_method` | string | yes | Full SootUp signature of the method containing the seed variable (e.g. `<com.example.Foo: void bar(int)>`) |
| `local_var` | string | yes | Local variable name within `seed_method` to trace provenance of |
| `unbounded` | bool | no | If `true`, follow provenance past method boundaries. Default: `false`. |

**Response:**

```json
{
  "nodes": [ { "id": "...", "label": "...", ... } ],
  "edges": [ { "from": "...", "to": "...", ... } ]
}
```

**Note:** `seed_method` must resolve to a concrete method with a body. Interface or abstract
methods will cause a 500.

**Example:**

```bash
curl -X POST http://localhost:8080/ddg-var \
  -H 'Content-Type: application/json' \
  -d '{
    "entry_class": "com.example.OrderService",
    "entry_method": "processOrder",
    "seed_method": "<com.example.OrderService: java.lang.String processOrder(int)>",
    "local_var": "amount"
  }'
```

---

### `POST /reaching-conditions`

Enumerate the branch conditions on every path from the entry method to a target line. Returns
one entry per path, each listing the conditions (with polarity) that must hold to reach the line.

**Request fields:**

| Field | Type | Required | Description |
|---|---|---|---|
| `from_class` | string | yes | Entry class FQCN |
| `from_method` | string | yes | Entry method simple name |
| `to_line` | int | yes | Target source line to reach |

**Response:**

```json
[
  {
    "path_index": 0,
    "conditions": [
      {
        "condition": "order != null",
        "polarity": true,
        "line": 20
      }
    ]
  },
  {
    "path_index": 1,
    "conditions": [
      {
        "condition": "order != null",
        "polarity": false,
        "line": 20
      }
    ]
  }
]
```

**Example:**

```bash
curl -X POST http://localhost:8080/reaching-conditions \
  -H 'Content-Type: application/json' \
  -d '{
    "from_class": "com.example.OrderService",
    "from_method": "processOrder",
    "to_line": 27
  }'
```
