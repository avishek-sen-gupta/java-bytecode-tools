"""Shared TypedDict types for the J2EE unified bean schema."""

from typing import TypedDict


class WiringEntry(TypedDict):
    source: str  # "explicit" | "implicit"
    via: str  # '<property ref="x"/>' | 'getBean("x")'


class UnifiedBean(TypedDict):
    fqcn: str
    scope: str
    framework: str  # "jsf" | "spring" | "struts"
    wiring: dict[str, WiringEntry]  # keyed by dep bean name
    metadata: dict  # framework-specific extras


class UnifiedBeans(TypedDict):
    beans: dict[str, UnifiedBean]  # keyed by bean name


class NavigationEntry(TypedDict):
    from_view: str  # source JSP path; "" for Struts (action-scoped, not view-scoped)
    from_action: str  # EL expression or action class; "" if absent
    outcome: str
    to_view: str


class NavigationRules(TypedDict):
    framework: str  # "jsf" | "struts"
    navigation: list[NavigationEntry]
