% prolog/lib/driver.pl
% Per-pass driver for the micro-pass pipeline.
% Invoked by prolog_runner.py for each pass.
%
% Usage:
%   swipl -g "main" prolog/lib/driver.pl -- input.pl pass.pl output.pl

:- module(driver, [main/0]).

main :-
    current_prolog_flag(argv, [InputFacts, PassFile, OutputFacts]),
    % Load dump_facts predicates into user module
    consult('prolog/lib/dump_facts'),
    declare_dynamic,
    consult(InputFacts),
    consult(PassFile),
    run_pass,
    dump_to_file(OutputFacts),
    halt(0).

main :-
    format(user_error, "Usage: swipl -g main driver.pl -- <input.pl> <pass.pl> <output.pl>~n", []),
    halt(1).
