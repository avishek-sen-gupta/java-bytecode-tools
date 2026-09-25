"""The manifest for a multi-tab page: several flows, each shown as one tab."""

from typing import NotRequired, TypedDict

from org.mojo.tools.flow_explain.viewmodel import ViewModel

NO_TRIGGER: "Trigger" = {}


class Trigger(TypedDict, total=False):
    """What starts the flow, as shown in the trigger bar: e.g. an HTTP route or a CICS transaction."""

    kind: str
    quote: str
    file: str
    line: int


class ManifestTab(TypedDict):
    label: str
    input: str
    narration: NotRequired[str]
    trigger: NotRequired[Trigger]
    cics_programs: NotRequired[list[str]]
    webgl_path: NotRequired[str]
    screen_html: NotRequired[str]


class Manifest(TypedDict):
    title: str
    tabs: list[ManifestTab]


class PageTab(TypedDict):
    label: str
    trigger: Trigger
    cics_programs: list[str]
    webgl_path: str
    screen_html: str
    vm: ViewModel


def page_tab(tab: ManifestTab, view_model: ViewModel) -> PageTab:
    return {
        "label": tab["label"],
        "trigger": tab.get("trigger", NO_TRIGGER),
        "cics_programs": tab.get("cics_programs", []),
        "webgl_path": tab.get("webgl_path", ""),
        "screen_html": tab.get("screen_html", ""),
        "vm": view_model,
    }
