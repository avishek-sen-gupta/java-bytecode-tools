"""HTML page renderers for the CFG web UI."""

import html as _html


def no_cfg_page(cls: str, method: str, reason: str, impls: list[tuple[str, str]] = []) -> str:
    impl_html = ""
    if impls:
        links = "".join(
            f'<li><a href="/cfg?class={c}&amp;method={_html.escape(m)}">{c}.{m}()</a></li>'
            for c, m in impls
        )
        impl_html = f"<div class='impls'><b>Known implementations:</b><ul>{links}</ul></div>"
    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>{cls}.{method}()</title>
  <style>
    body {{ margin: 0; background: #fff; font-family: monospace; }}
    .header {{ padding: 8px 16px; background: #f5f5f5; border-bottom: 1px solid #ddd; }}
    .msg {{ padding: 16px; color: #888; }}
    .impls {{ padding: 0 16px 16px; }}
    .impls ul {{ margin: 4px 0; padding-left: 20px; }}
    .impls a {{ color: #0066cc; }}
  </style>
</head>
<body>
  <div class="header">{cls}.{method}()</div>
  <div class="msg">{reason}</div>
  {impl_html}
</body>
</html>"""


def cfg_page(svg: str, cls: str, method: str) -> str:
    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>{cls}.{method}()</title>
  <style>
    body {{ margin: 0; background: #fff; font-family: monospace; }}
    .header {{ padding: 8px 16px; background: #f5f5f5; border-bottom: 1px solid #ddd; }}
    .cfg {{ padding: 16px; }}
  </style>
</head>
<body>
  <div class="header">{cls}.{method}()</div>
  <div class="cfg">{svg}</div>
</body>
</html>"""
