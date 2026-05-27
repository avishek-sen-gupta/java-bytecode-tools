-- All tables use UUID as first column (id). No FK enforcement in DuckDB.

CREATE TABLE IF NOT EXISTS clazz (
    id UUID PRIMARY KEY,
    class_name TEXT NOT NULL,
    superclass TEXT NOT NULL,
    is_interface BOOLEAN NOT NULL,
    is_abstract BOOLEAN NOT NULL,
    is_enum BOOLEAN NOT NULL,
    scope TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS class_interface (
    id UUID PRIMARY KEY,
    class_name TEXT NOT NULL,
    interface_name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS class_annotation (
    id UUID PRIMARY KEY,
    class_name TEXT NOT NULL,
    annotation_type TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS method (
    id UUID PRIMARY KEY,
    method_sig TEXT NOT NULL,
    class_name TEXT NOT NULL,
    method_name TEXT NOT NULL,
    return_type TEXT NOT NULL,
    is_static BOOLEAN NOT NULL,
    is_abstract BOOLEAN NOT NULL,
    is_native BOOLEAN NOT NULL,
    visibility TEXT NOT NULL,
    scope TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS method_param (
    id UUID PRIMARY KEY,
    method_sig TEXT NOT NULL,
    position INTEGER NOT NULL,
    param_type TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS method_annotation (
    id UUID PRIMARY KEY,
    method_sig TEXT NOT NULL,
    annotation_type TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS field (
    id UUID PRIMARY KEY,
    field_sig TEXT NOT NULL,
    class_name TEXT NOT NULL,
    field_name TEXT NOT NULL,
    field_type TEXT NOT NULL,
    is_static BOOLEAN NOT NULL,
    visibility TEXT NOT NULL,
    scope TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS local (
    id UUID PRIMARY KEY,
    method_sig TEXT NOT NULL,
    local_name TEXT NOT NULL,
    local_type TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS statement (
    id UUID PRIMARY KEY,
    stmt_id TEXT NOT NULL,
    method_sig TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    line INTEGER NOT NULL,
    stmt_kind TEXT NOT NULL,
    jimple TEXT NOT NULL,
    ast JSON NOT NULL,
    block_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cfg_block_edge (
    id UUID PRIMARY KEY,
    method_sig TEXT NOT NULL,
    from_block_id TEXT NOT NULL,
    to_block_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    label TEXT
);

CREATE TABLE IF NOT EXISTS cfg_trap (
    id UUID PRIMARY KEY,
    method_sig TEXT NOT NULL,
    exception_type TEXT NOT NULL,
    handler_block_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cfg_trap_covers (
    id UUID PRIMARY KEY,
    method_sig TEXT NOT NULL,
    handler_block_id TEXT NOT NULL,
    covered_block_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS trap (
    id UUID PRIMARY KEY,
    method_sig TEXT NOT NULL,
    exception_type TEXT NOT NULL,
    begin_stmt_id TEXT NOT NULL,
    end_stmt_id TEXT NOT NULL,
    handler_stmt_id TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS invocation (
    id UUID PRIMARY KEY,
    stmt_id TEXT NOT NULL,
    method_sig TEXT NOT NULL,
    invoke_kind TEXT NOT NULL,
    target_sig TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS invocation_arg (
    id UUID PRIMARY KEY,
    stmt_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    arg_local TEXT NOT NULL,
    arg_type TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS field_read (
    id UUID PRIMARY KEY,
    stmt_id TEXT NOT NULL,
    method_sig TEXT NOT NULL,
    field_sig TEXT NOT NULL,
    base_local TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS field_write (
    id UUID PRIMARY KEY,
    stmt_id TEXT NOT NULL,
    method_sig TEXT NOT NULL,
    field_sig TEXT NOT NULL,
    base_local TEXT NOT NULL,
    rhs_local TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS static_field_read (
    id UUID PRIMARY KEY,
    stmt_id TEXT NOT NULL,
    method_sig TEXT NOT NULL,
    field_sig TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS static_field_write (
    id UUID PRIMARY KEY,
    stmt_id TEXT NOT NULL,
    method_sig TEXT NOT NULL,
    field_sig TEXT NOT NULL,
    rhs_local TEXT NOT NULL
);
