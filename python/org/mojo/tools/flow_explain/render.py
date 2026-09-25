"""The page: an HTML template with the view model embedded as JSON. The template's script draws
the view model and nothing else."""

import html
import json
from collections.abc import Mapping
from pathlib import Path

from org.mojo.tools.flow_explain.manifest import PageTab

TEMPLATE_PATH = Path(__file__).parent / "template.html"
TITLE_SLOT = "{{TITLE}}"
MODEL_SLOT = "{{VIEW_MODEL}}"


def embed_json(value: object) -> str:
    """JSON that cannot end the <script> element it sits in."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True).replace("</", "<\\/")


def render_page(view_model: Mapping[str, object], template: str) -> str:
    return template.replace(
        TITLE_SLOT, html.escape(str(view_model.get("title", "")))
    ).replace(MODEL_SLOT, embed_json(view_model))


def render_multi_page(title: str, tabs: list[PageTab], template: str) -> str:
    payload = {"multi": True, "title": title, "tabs": tabs}
    return template.replace(TITLE_SLOT, html.escape(title)).replace(
        MODEL_SLOT, embed_json(payload)
    )
