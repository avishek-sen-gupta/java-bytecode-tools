# Usages Endpoint Design

## Goal

Add a `POST /usages` endpoint to the bytecode API server that returns statement-level usages of a named field or method across the entire scanned project.

## Architecture

A single endpoint handles both field and method usages, branching on which parameter is provided. Field mode extracts `JFieldRef` occurrences from `JAssignStmt` nodes; method mode reuses the existing `extractInvoke` infrastructure. Results are a flat list of usage records — no grouping, no source text.

## Request

```json
{ "class": "com.example.Foo", "field": "myField" }
```
or
```json
{ "class": "com.example.Foo", "method": "doSomething" }
```

- `class` (required): fully-qualified declaring class name
- `field` (optional): field name — triggers field-access scan
- `method` (optional): method name — triggers call-site scan
- Exactly one of `field` or `method` must be present; otherwise 400.

## Response

```json
{
  "usages": [
    {
      "class": "com.example.Bar",
      "method": "processOrder",
      "method_signature": "<com.example.Bar: void processOrder(int)>",
      "line": 42,
      "kind": "read"
    }
  ],
  "metadata": {
    "tool": "usages",
    "class": "com.example.Foo",
    "field": "myField"
  }
}
```

- `kind`: `"read"` or `"write"` for field mode; `"invoke"` for method mode
- No source text is returned — look it up via `/ftrace` if needed
- No sorting guarantee

## Components

### `StmtAnalyzer` — `extractFieldRefs(Stmt)`

New method returning a list of `{FieldSignature fieldSig, String kind}` pairs for a single statement.

- Write: LHS of `JAssignStmt` is `JInstanceFieldRef` or `JStaticFieldRef` → `kind = "write"`
- Read: RHS of `JAssignStmt` contains `JInstanceFieldRef` or `JStaticFieldRef` → `kind = "read"`
- All other statement types → empty list

### `UsagesBuilder`

New class in `bytecode-analysis`. Scans `tracer.getProjectClasses()` — same pattern as `ReverseCallTreeBuilder.buildReverseMap()`.

- **Field mode**: for each statement call `extractFieldRefs`, filter by `declClass == class && name == field`
- **Method mode**: call existing `extractInvoke`, filter by `declClass == class && name == method`
- Returns `Map<String, Object>` with `usages` list and `metadata`

### `UsagesHandler`

New handler in `bytecode-api/handlers`. Validates request (exactly one of `field`/`method`), delegates to `UsagesBuilder`, returns result as JSON.

### `ApiServer`

Add `.post("/usages", new UsagesHandler(context))`.

## Testing

- Unit tests for `StmtAnalyzer.extractFieldRefs`: read, write, non-field stmt → empty
- Unit tests for `UsagesBuilder`: field mode and method mode against test-fixtures classes
- No new E2E shell test required (covered by existing test infrastructure)
