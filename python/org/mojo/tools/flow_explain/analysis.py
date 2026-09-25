"""The structures both the narration stage and page assembly derive from one graph: method views,
chapters and region trees. Sharing them keeps narration keys aligned with the view model.
"""

from collections.abc import Callable
from dataclasses import dataclass

from org.mojo.tools.flow_explain.graph import (
    MethodGraph,
    XcfgGraph,
    XcfgNode,
    method_graphs,
)
from org.mojo.tools.flow_explain.significance import (
    chapter_methods,
    classifier,
    external_to,
    owner,
)
from org.mojo.tools.flow_explain.structure import Region, RegionKind, build_region_tree

# Exits and "always" markers say everything on the canvas; a card beside them would only repeat it.
UNCARDED = frozenset({RegionKind.SEQUENCE, RegionKind.EXIT, RegionKind.ALWAYS})


@dataclass(frozen=True)
class Analysis:
    root: str
    methods: dict[str, MethodGraph]
    chapter_sigs: list[str]
    trees: dict[str, Region]
    nodes: dict[str, XcfgNode]
    is_external: Callable[[str], bool]


def analyse(graph: XcfgGraph, hidden_prefixes: list[str]) -> Analysis:
    methods = method_graphs(graph)
    is_external = external_to(methods, hidden_prefixes)
    chapters = chapter_methods(methods, is_external)
    chapter_sigs = [s for s in methods if s in chapters]
    classify = classifier(frozenset(chapter_sigs), is_external)
    return Analysis(
        root=graph["root"],
        methods=methods,
        chapter_sigs=chapter_sigs,
        trees={s: build_region_tree(methods[s], classify) for s in chapter_sigs},
        nodes={i: n for m in methods.values() for i, n in m.nodes.items()},
        is_external=is_external,
    )


def all_regions(region: Region) -> list[Region]:
    """The region and everything nested in it: children, arm bodies, failure handlers."""
    return (
        [region]
        + [r for c in region.children for r in all_regions(c)]
        + [r for a in region.arms for r in all_regions(a.body)]
        + [r for f in region.failures for r in all_regions(f.handler)]
    )


def method_title(signature: str) -> str:
    """`<pkg.Class: R m(A)>` → `Class.m`."""
    return f"{owner(signature).rsplit('.', 1)[-1].split('$')[-1]}.{signature.split(' ')[2].split('(')[0]}"


def package_of(signature: str) -> str:
    return owner(signature).rsplit(".", 1)[0]
