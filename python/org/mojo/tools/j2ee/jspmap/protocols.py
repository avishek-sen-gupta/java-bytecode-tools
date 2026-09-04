"""Shared types and plugin protocols for jspmap."""

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class BeanInfo:
    name: str  # logical bean name (e.g. "orderAction")
    fqcn: str  # fully qualified class name
    scope: str  # scope string (request / session / application / none)
    properties: dict = field(
        default_factory=dict
    )  # {prop_name: {"value": ...} or {"ref": ...}}
    autowire: str = ""  # autowire strategy (e.g. "byName", "byType", "")


class BeanResolver(Protocol):
    """Resolves a bean registry from an input supplied at construction.

    Implementors take unlike inputs -- a config file, a list of config files, a set of source
    roots -- which is why the input is not a parameter here: the only thing they share is what
    they produce.
    """

    def resolve(self) -> dict[str, BeanInfo]: ...
