"""`method_universe` — every method the graph knows, not just the ones that call something.

`callees` is keyed by CALLER, so a leaf is absent from its keys. Property getters are almost all
leaves (`return this.field` has no invoke in it), so a consumer that resolves a name by scanning
caller keys silently cannot see them, and the miss is indistinguishable from "no such method".
These tests pin each of the four sources the universe unions, and the pre-schema fallback.
"""

from org.mojo.tools.calltree import method_universe

CALLER = "<com.example.web.OrderAction: void submit()>"
CALLEE = "<com.example.svc.OrderService: void place()>"
LEAF_GETTER = "<com.example.web.OrderAction: int getTotal()>"
ROOT = "<com.example.web.OrderAction: void init()>"


class TestSources:
    def test_a_caller_is_in_the_universe(self):
        assert CALLER in method_universe({"callees": {CALLER: [CALLEE]}})

    def test_a_callee_that_calls_nothing_is_in_the_universe(self):
        # The reason the union exists at all: CALLEE is not a key here.
        universe = method_universe({"callees": {CALLER: [CALLEE]}})
        assert CALLEE in universe

    def test_a_method_that_neither_calls_nor_is_called_is_in_the_universe(self):
        # A leaf getter nobody in this graph calls: only methodLines knows it was scanned.
        universe = method_universe(
            {
                "callees": {CALLER: []},
                "methodLines": {LEAF_GETTER: {"start": 10, "end": 12}},
            }
        )
        assert LEAF_GETTER in universe

    def test_a_seed_root_is_in_the_universe(self):
        # On a root-seeded graph seededFrom is the authoritative statement of what was in scope,
        # and a root whose body calls nothing appears nowhere else.
        assert ROOT in method_universe({"callees": {}, "seededFrom": [ROOT]})

    def test_the_universe_is_the_union_of_all_four(self):
        assert method_universe(
            {
                "callees": {CALLER: [CALLEE]},
                "methodLines": {LEAF_GETTER: {}},
                "seededFrom": [ROOT],
            }
        ) == frozenset({CALLER, CALLEE, LEAF_GETTER, ROOT})


class TestShape:
    def test_a_bare_callees_map_is_accepted(self):
        # A pre-schema callgraph.json IS the callees map, with no wrapper keys at all.
        assert method_universe({CALLER: [CALLEE]}) == frozenset({CALLER, CALLEE})

    def test_a_wrapped_graph_does_not_treat_its_wrapper_keys_as_methods(self):
        universe = method_universe(
            {"callees": {CALLER: []}, "methodLines": {}, "seededFrom": []}
        )
        assert universe == frozenset({CALLER})

    def test_an_empty_graph_has_an_empty_universe(self):
        assert method_universe({}) == frozenset()

    def test_the_result_is_hashable_and_deduplicated(self):
        # frozenset because consumers hold it across a whole run and membership-test per binding.
        universe = method_universe(
            {"callees": {CALLER: [CALLEE, CALLEE]}, "methodLines": {CALLER: {}}}
        )
        assert isinstance(universe, frozenset)
        assert universe == frozenset({CALLER, CALLEE})
