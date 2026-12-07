"""Render a guide as a standalone, printable HTML page (also used for exports)."""
import html
import re
import time

CSS = """
:root{--ink:#1d2333;--muted:#667085;--line:#e6e8ef;--accent:#f25c2a;--bg:#f7f7fb}
*{box-sizing:border-box}
body{margin:0;font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;color:var(--ink);background:var(--bg)}
.wrap{max-width:880px;margin:0 auto;padding:40px 20px 80px}
.brand{font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:var(--accent);font-weight:700}
h1{font-size:32px;line-height:1.2;margin:8px 0 10px}
.summary{color:var(--muted);font-size:17px;margin:0 0 12px}
.meta{color:var(--muted);font-size:13px;display:flex;gap:16px;flex-wrap:wrap;align-items:center}
.actions{margin-left:auto;display:flex;gap:8px}
.actions a,.actions button{font:inherit;font-size:13px;border:1px solid var(--line);background:#fff;color:var(--ink);
  padding:6px 12px;border-radius:8px;text-decoration:none;cursor:pointer}
ol.steps{list-style:none;padding:0;margin:28px 0 0;counter-reset:s}
.step{background:#fff;border:1px solid var(--line);border-radius:14px;padding:20px 22px;margin:0 0 18px;
  counter-increment:s;break-inside:avoid;page-break-inside:avoid}
.step-head{display:flex;gap:14px;align-items:flex-start}
.step-head:before{content:counter(s);flex:0 0 30px;height:30px;border-radius:50%;background:var(--accent);color:#fff;
  font-weight:700;display:grid;place-items:center;font-size:15px}
.step-text{font-size:17px;padding-top:2px}
.step-text code{background:#f1f2f6;padding:1px 6px;border-radius:5px;font-size:.92em}
.tip{margin:12px 0 0 44px;padding:10px 14px;border-left:3px solid var(--accent);background:#fff6f2;border-radius:0 8px 8px 0;
  font-size:15px;color:#5b3a2e}
.step img{display:block;width:100%;margin:16px 0 0;border-radius:10px;border:1px solid var(--line)}
footer{margin-top:40px;color:var(--muted);font-size:13px;text-align:center}
@media print{body{background:#fff}.wrap{padding:0}.actions{display:none}.step{border-color:#ddd}}
"""


def inline_md(text: str) -> str:
    s = html.escape(text or "")
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
    return s


def render_guide(guide: dict, img_src, actions_html: str = "", auto_print: bool = False) -> str:
    """img_src(step) -> URL/data URI or None."""
    steps_html = []
    for s in guide["steps"]:
        src = img_src(s)
        img = f'<img src="{src}" alt="Screenshot for this step" loading="lazy">' if src else ""
        tip = f'<div class="tip">{inline_md(s["tip"])}</div>' if s.get("tip") else ""
        steps_html.append(f'<li class="step"><div class="step-head"><div class="step-text">{inline_md(s["text"])}'
                          f'</div></div>{tip}{img}</li>')
    n = len(guide["steps"])
    date = time.strftime("%B %-d, %Y", time.localtime(guide["updated_at"]))
    summary = f'<p class="summary">{inline_md(guide["description"])}</p>' if guide.get("description") else ""
    script = "<script>window.addEventListener('load',()=>setTimeout(()=>print(),300))</script>" if auto_print else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(guide["title"])}</title><style>{CSS}</style></head>
<body><main class="wrap">
<div class="brand">How-to guide</div>
<h1>{html.escape(guide["title"])}</h1>{summary}
<div class="meta"><span>{n} step{'s' if n != 1 else ''}</span><span>Updated {date}</span>
<div class="actions">{actions_html}</div></div>
<ol class="steps">{''.join(steps_html)}</ol>
<footer>Made with Trailmark</footer>
</main>{script}</body></html>"""


def render_markdown(guide: dict, img_name) -> str:
    out = [f"# {guide['title']}", ""]
    if guide.get("description"):
        out += [guide["description"], ""]
    for i, s in enumerate(guide["steps"], 1):
        out.append(f"{i}. {s['text']}")
        if s.get("tip"):
            out.append(f"   > **Tip:** {s['tip']}")
        name = img_name(s)
        if name:
            out += ["", f"   ![Step {i}]({name})"]
        out.append("")
    return "\n".join(out)
