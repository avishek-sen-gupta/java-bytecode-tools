% prolog/test-fixtures/roundtrip_input.pl
% Minimal factbase exercising all predicate groups.
% Used by test_prolog_roundtrip.sh to validate dump_facts.pl roundtrip.

% --- Identity ---
:- discontiguous type/3, type_arg/3, method_id/2, method_class/2, method_name/2.
:- discontiguous method_return_type/2, method_param_type/3.
:- discontiguous class_id/2, class_package/2, class_short_name/2.
:- discontiguous field_id/2, field_class/2, field_name/2, field_type/2.
:- discontiguous entry_point/1.

type(t1, class, "java.lang.String").
type(t2, primitive, "int").
type_arg(t1, 0, t2).
method_id(m1, "<com.example.Foo: void bar(int)>").
method_class(m1, c1).
method_name(m1, "bar").
method_return_type(m1, t1).
method_param_type(m1, 0, t2).
class_id(c1, "com.example.Foo").
class_package(c1, "com.example").
class_short_name(c1, "Foo").
field_id(f1, "<com.example.Foo: int count>").
field_class(f1, c1).
field_name(f1, "count").
field_type(f1, t2).
entry_point(m1).

% --- CFG ---
:- discontiguous cfg_block/3, cfg_edge/5, cfg_trap/4, cfg_trap_covers/4.
:- discontiguous cfg_stmt/5, cfg_stmt_call/5, cfg_stmt_assign/5, cfg_branch/3.

cfg_block(m1, b0, entry).
cfg_block(m1, b1, normal).
cfg_edge(m1, b0, b1, unconditional, 0).
cfg_stmt(m1, b0, 0, s1, identity).
cfg_branch(m1, b1, s2).

% --- Statements ---
:- discontiguous identity_stmt/6, assigns_expr/6, invokes/6, return_void/4, nop_stmt/4.

identity_stmt(m1, b0, 0, s1, "r0", t1).
assigns_expr(m1, b1, 0, s2, "i0", e1).
invokes(m1, b1, 1, s3, m1, virtual).
return_void(m1, b1, 2, s4).

% --- Expressions ---
:- discontiguous expr_var/4, expr_const_int/4, expr_const_string/4.

expr_var(m1, e1, s2, "r0").
expr_const_int(m1, e2, s2, 42).
expr_const_string(m1, e3, s3, "hello").

% --- Auxiliary ---
:- discontiguous stmt_in_block/5, invoke_arg_expr/5, invoke_type/4.

stmt_in_block(m1, b0, 0, s1, identity).
invoke_arg_expr(m1, s3, 0, e2, "int").
invoke_type(m1, s3, m1, virtual).

% --- Dataflow ---
:- discontiguous data_flows/6, calls/4.

data_flows(m1, m1, s1, m1, s2, local).
calls(m1, s3, m1, virtual).

% --- AST ---
:- discontiguous ast_node/5, ast_node_text/2, ast_child/3.
:- discontiguous ast_in_method/2, ast_in_class/2, ast_class_decl/6.

ast_node(a1, "class_declaration", c1, 1, 50).
ast_node_text(a1, "public class Foo {}").
ast_child(a1, 0, a2).
ast_node(a2, "method_declaration", c1, 5, 10).
ast_in_method(a2, m1).
ast_in_class(a1, c1).
ast_class_decl(c1, "Foo", "com.example", "class", a1, "public").
