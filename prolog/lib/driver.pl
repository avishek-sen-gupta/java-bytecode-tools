% prolog/lib/driver.pl
% Per-pass driver for the micro-pass pipeline.
% Invoked by prolog_runner.py for each pass.
%
% Usage:
%   swipl -g "main" prolog/lib/driver.pl -- input.pl pass.pl output.pl

:- module(driver, [main/0]).

% Resolve dump_facts.pl relative to this file's directory at load time.
:- prolog_load_context(directory, Dir),
   atomic_list_concat([Dir, '/dump_facts'], DumpFactsPath),
   assert(dump_facts_path(DumpFactsPath)).

main :-
    current_prolog_flag(argv, [InputFacts, PassFile, OutputFacts]),
    % Load dump_facts predicates into user module
    dump_facts_path(DFPath),
    consult(DFPath),
    declare_dynamic,
    consult(InputFacts),
    consult(PassFile),
    run_pass,
    dump_to_file(OutputFacts),
    halt(0).

main :-
    format(user_error, "Usage: swipl -g main driver.pl -- <input.pl> <pass.pl> <output.pl>~n", []),
    halt(1).
