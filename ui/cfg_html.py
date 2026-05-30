"""HTML page renderers for the CFG web UI."""

import html as _html


def overloads_page(cls: str, method: str, lines: list[int]) -> str:
    """Disambiguation page listing each overload as a link with its declaration line."""
    links = "".join(
        f'<li><a href="/cfg?class={_html.escape(cls)}&amp;method={_html.escape(method)}&amp;line={line}">'
        f"{_html.escape(method)}() at line {line}"
        f"</a></li>"
        for line in lines
    )
    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>{_html.escape(cls)}.{_html.escape(method)}() — choose overload</title>
  <style>
    body {{ margin: 0; background: #fff; font-family: monospace; }}
    .header {{ padding: 8px 16px; background: #f5f5f5; border-bottom: 1px solid #ddd; }}
    .msg {{ padding: 16px; }}
    ul {{ padding-left: 20px; margin: 0 0 16px 16px; }}
    a {{ color: #0066cc; }}
  </style>
</head>
<body>
  <div class="header">{_html.escape(cls)}.{_html.escape(method)}()</div>
  <div class="msg">Multiple overloads found. Choose one:</div>
  <ul>{links}</ul>
</body>
</html>"""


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
    body {{ margin: 0; overflow: hidden; background: #fff; font-family: monospace; }}
    .header {{ padding: 8px 16px; background: #f5f5f5; border-bottom: 1px solid #ddd; }}
    .cfg {{ position: fixed; top: 37px; left: 0; right: 0; bottom: 0; overflow: hidden; cursor: grab; }}
    .cfg.dragging {{ cursor: grabbing; }}
    .cfg svg {{ transform-origin: 0 0; display: block; }}
  </style>
</head>
<body>
  <div class="header">{cls}.{method}()</div>
  <div class="cfg" id="viewport">{svg}</div>
  <script>
    (function () {{
      const vp = document.getElementById('viewport');
      const svg = vp.querySelector('svg');
      let scale = 1, tx = 0, ty = 0, dragging = false, ox = 0, oy = 0;

      function apply() {{
        svg.style.transform = 'translate(' + tx + 'px,' + ty + 'px) scale(' + scale + ')';
      }}

      vp.addEventListener('wheel', function (e) {{
        e.preventDefault();
        const rect = vp.getBoundingClientRect();
        const mx = e.clientX - rect.left, my = e.clientY - rect.top;
        const factor = e.deltaY < 0 ? 1.12 : 1 / 1.12;
        tx = mx - (mx - tx) * factor;
        ty = my - (my - ty) * factor;
        scale *= factor;
        apply();
      }}, {{ passive: false }});

      vp.addEventListener('mousedown', function (e) {{
        dragging = true; ox = e.clientX - tx; oy = e.clientY - ty;
        vp.classList.add('dragging');
      }});
      window.addEventListener('mousemove', function (e) {{
        if (!dragging) return;
        tx = e.clientX - ox; ty = e.clientY - oy; apply();
      }});
      window.addEventListener('mouseup', function () {{
        dragging = false; vp.classList.remove('dragging');
      }});
    }})();
  </script>
</body>
</html>"""
