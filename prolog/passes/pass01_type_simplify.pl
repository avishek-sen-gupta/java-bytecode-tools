% prolog/passes/pass01_type_simplify.pl
% Strips 'java.lang.' prefix from class type names in the type/3 registry.
% e.g. "java.lang.String" → "String", "java.lang.Object" → "Object"
%
% Type IDs (t1, t2, ...) are unchanged. Only the raw name string in type/3
% is rewritten, so all referencing predicates (method_return_type, field_type,
% method_param_type, type_arg, identity_stmt) remain valid without modification.
%
% No module declaration: loaded into driver module context so dynamic
% predicates (type/3, etc.) are directly accessible.

run_pass :-
    forall(
        (type(TId, Kind, Raw), simplify_type(Raw, Simple), Raw \= Simple),
        (retract(type(TId, Kind, Raw)), assertz(type(TId, Kind, Simple)))
    ).

simplify_type(Raw, Simple) :-
    atom_string(RawAtom, Raw),
    atom_concat('java.lang.', Tail, RawAtom),
    !,
    atom_string(Tail, Simple).
simplify_type(Name, Name).
