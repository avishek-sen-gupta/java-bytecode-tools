% prolog/lib/dump_facts.pl
% Shared dump utility for the micro-pass pipeline.
% Serializes all in-memory facts to a file in referential order.
%
% Predicate registry must stay in sync with python/prolog_render.py
% (see _DISCONTIGUOUS_PREDICATES list, ~line 980).

% --- Predicate registry (grouped for referential ordering) ---

fact_group(identity, [
    type/3, type_arg/3,
    method_id/2, method_class/2, method_name/2,
    method_return_type/2, method_param_type/3,
    class_id/2, class_package/2, class_short_name/2,
    field_id/2, field_class/2, field_name/2, field_type/2,
    entry_point/1
]).

fact_group(cfg, [
    cfg_block/3, cfg_edge/5, cfg_trap/4, cfg_trap_covers/4,
    cfg_stmt/5, cfg_stmt_call/5, cfg_stmt_assign/5, cfg_branch/3
]).

fact_group(stmt, [
    identity_stmt/6, assigns_expr/6, assigns_field/7,
    assigns_static_field/6, assigns_array/7,
    invokes/6, assign_invokes/7,
    returns_expr/5, return_void/4, throw_stmt/5,
    switch_stmt/5, monitor_enter/5, monitor_exit/5, nop_stmt/4
]).

fact_group(expr, [
    expr_var/4, expr_const_int/4, expr_const_string/4, expr_const_null/3,
    expr_binop/6, expr_cmp/6, expr_cmp_const/6,
    expr_instanceof/5, expr_cast/5, expr_null_check/5,
    expr_neg/4, expr_length/4,
    expr_field_read/5, expr_static_field_read/4, expr_array_read/5,
    expr_new/4, expr_new_array/5, expr_new_multi_array/5,
    expr_caught_exception/4, expr_phi/3
]).

fact_group(auxiliary, [
    stmt_in_block/5, branch_expr/4, invoke_arg_expr/5,
    invoke_type/4, switch_case/5, switch_default/4, phi_input/5
]).

fact_group(dataflow, [
    calls/4, data_flows/6, heap_flow/6
]).

fact_group(ast, [
    ast_node/5, ast_node_text/2, ast_child/3,
    ast_in_method/2, ast_in_class/2,
    ast_class_decl/6, ast_method_decl/6, ast_field_decl/5,
    ast_param_decl/6, ast_local_var_decl/5,
    ast_import/3, ast_modifier/2, ast_annotation/2
]).

% --- Group ordering (referential order) ---

group_order([identity, cfg, stmt, expr, auxiliary, dataflow, ast]).

% --- Dynamic declarations ---

declare_dynamic :-
    forall(
        (fact_group(_, Preds), member(Name/Arity, Preds)),
        dynamic(Name/Arity)
    ).

% --- Dump to file ---

dump_to_file(Path) :-
    open(Path, write, S),
    group_order(Groups),
    dump_groups(S, Groups),
    close(S).

dump_groups(_, []).
dump_groups(S, [Group | Rest]) :-
    fact_group(Group, Preds),
    format(S, "% === ~w ===~n", [Group]),
    dump_predicates(S, Preds),
    format(S, "~n", []),
    dump_groups(S, Rest).

dump_predicates(_, []).
dump_predicates(S, [Name/Arity | Rest]) :-
    functor(Template, Name, Arity),
    forall(
        Template,
        (writeq(S, Template), write(S, '.\n'))
    ),
    dump_predicates(S, Rest).
