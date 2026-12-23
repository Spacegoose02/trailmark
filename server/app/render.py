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
.langs{display:flex;gap:6px;align-items:center}.langs a{color:var(--accent);text-decoration:none}
.guide-me{background:var(--accent)!important;color:#fff!important;border-color:var(--accent)!important;font-weight:600}
@media print{body{background:#fff}.wrap{padding:0}.actions,.langs{display:none}.step{border-color:#ddd}}
"""


def inline_md(text: str) -> str:
    s = html.escape(text or "")
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
    return s


def _steps_html(guide: dict, img_src) -> str:
    out = []
    for s in guide["steps"]:
        src = img_src(s)
        img = f'<img src="{src}" alt="Screenshot for this step" loading="lazy">' if src else ""
        tip = f'<div class="tip">{inline_md(s["tip"])}</div>' if s.get("tip") else ""
        out.append(f'<li class="step" id="step-{s["id"]}"><div class="step-head"><div class="step-text">'
                   f'{inline_md(s["text"])}</div></div>{tip}{img}</li>')
    return f'<ol class="steps">{"".join(out)}</ol>'


EMBED_CSS = """
body{background:#fff}.wrap{padding:16px 14px 12px;max-width:none}h1{font-size:22px;margin:0 0 6px}
.summary{font-size:15px}.step{padding:14px 16px;margin:0 0 12px}.step-text{font-size:15px}
.open-full{font-size:13px;color:var(--accent);text-decoration:none;margin-left:auto}
"""
# Lets a wiki page size the iframe to fit the guide (Confluence, SharePoint and others listen for this).
EMBED_JS = """<script>const tmSize=()=>parent.postMessage({type:'trailmark:height',height:document.documentElement.scrollHeight},'*');
addEventListener('load',tmSize);new ResizeObserver(tmSize).observe(document.body)</script>"""

# Shown on the share page; the Trailmark browser extension turns it into an on-screen walkthrough.
GUIDE_ME = """<button class="guide-me" id="tm-guide-me" hidden title="Opens the app and points at each thing to click">
&#9654; Guide me</button>
<script>
(() => {
  const b = document.getElementById('tm-guide-me');
  const show = () => { if (document.documentElement.dataset.trailmarkExtension) b.hidden = false; };
  show(); addEventListener('trailmark:extension', show); setTimeout(show, 600);
  b.onclick = () => postMessage({ type: 'trailmark:guide-me', guide: location.origin + '{base}/guide.json' }, location.origin);
})();
</script>"""


def render_guide(guide: dict, img_src, actions_html: str = "", auto_print: bool = False, embed: bool = False,
                 full_url: str = "", languages_html: str = "", markdown_url: str = "") -> str:
    """img_src(step) -> URL/data URI or None."""
    n = len(guide["steps"])
    date = time.strftime("%B %-d, %Y", time.localtime(guide["updated_at"]))
    summary = f'<p class="summary">{inline_md(guide["description"])}</p>' if guide.get("description") else ""
    script = "<script>window.addEventListener('load',()=>setTimeout(()=>print(),300))</script>" if auto_print else ""
    lang = f' lang="{html.escape(guide["language_code"])}"' if guide.get("language_code") else ' lang="en"'
    alternate = f'\n<link rel="alternate" type="text/markdown" href="{html.escape(markdown_url)}">' if markdown_url else ""
    if embed:
        return f"""<!DOCTYPE html>
<html{lang}><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(guide["title"])}</title><style>{CSS}{EMBED_CSS}</style><base target="_blank"></head>
<body><main class="wrap"><h1>{html.escape(guide["title"])}</h1>{summary}
<div class="meta"><span>{n} step{'s' if n != 1 else ''}</span>
<a class="open-full" href="{html.escape(full_url)}">Open full guide &#8599;</a></div>
{_steps_html(guide, img_src)}</main>{EMBED_JS}</body></html>"""
    return f"""<!DOCTYPE html>
<html{lang}><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(guide["title"])}</title>{alternate}<style>{CSS}</style></head>
<body><main class="wrap">
<div class="brand">How-to guide</div>
<h1>{html.escape(guide["title"])}</h1>{summary}
<div class="meta"><span>{n} step{'s' if n != 1 else ''}</span><span>Updated {date}</span>{languages_html}
<div class="actions">{actions_html}</div></div>
{_steps_html(guide, img_src)}
<footer>Made with Trailmark</footer>
</main>{script}</body></html>"""


def render_page(page: dict, sections: list[dict], actions_html: str = "", auto_print: bool = False) -> str:
    """A Page: an intro, then headings, text blocks and whole guides in order, with a table of contents.

    sections: [{"type": "heading"|"text", "text"} | {"type": "guide", "guide", "img_src"}]"""
    toc, body = [], []
    for i, sec in enumerate(sections):
        if sec["type"] == "heading":
            body.append(f'<h2 class="page-h" id="s{i}">{html.escape(sec["text"])}</h2>')
            toc.append(f'<li class="toc-h"><a href="#s{i}">{html.escape(sec["text"])}</a></li>')
        elif sec["type"] == "text":
            paras = "".join(f"<p>{inline_md(p)}</p>" for p in sec["text"].split("\n\n") if p.strip())
            body.append(f'<div class="page-text">{paras}</div>')
        elif sec["type"] == "guide":
            g = sec["guide"]
            summary = f'<p class="summary">{inline_md(g["description"])}</p>' if g.get("description") else ""
            body.append(f'<section class="page-guide" id="s{i}"><h3>{html.escape(g["title"])}</h3>{summary}'
                        f'{_steps_html(g, sec["img_src"])}</section>')
            n = len(g["steps"])
            toc.append(f'<li><a href="#s{i}">{html.escape(g["title"])}</a> '
                       f'<span class="muted">{n} step{"s" if n != 1 else ""}</span></li>')
    date = time.strftime("%B %-d, %Y", time.localtime(page["updated_at"]))
    intro = f'<p class="summary">{inline_md(page["description"])}</p>' if page.get("description") else ""
    script = "<script>window.addEventListener('load',()=>setTimeout(()=>print(),300))</script>" if auto_print else ""
    toc_html = f'<nav class="toc"><strong>Contents</strong><ul>{"".join(toc)}</ul></nav>' if toc else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(page["title"])}</title><style>{CSS}{PAGE_CSS}</style></head>
<body><main class="wrap">
<div class="brand">Trailmark page</div>
<h1>{html.escape(page["title"])}</h1>{intro}
<div class="meta"><span>Updated {date}</span><div class="actions">{actions_html}</div></div>
{toc_html}{''.join(body)}
<footer>Made with Trailmark</footer>
</main>{script}</body></html>"""


PAGE_CSS = """
.toc{background:#fff;border:1px solid var(--line);border-radius:14px;padding:16px 22px;margin:24px 0}
.toc ul{margin:8px 0 0;padding-left:18px}.toc li{margin:3px 0}.toc a{color:var(--ink)}
.toc .toc-h{list-style:none;margin:12px 0 2px -18px;font-weight:700}.muted{color:var(--muted)}
.page-h{font-size:24px;margin:40px 0 8px;padding-top:8px;border-top:2px solid var(--line)}
.page-guide{margin:28px 0 0}.page-guide h3{font-size:21px;margin:0 0 6px}
.page-guide ol.steps{margin-top:14px}.page-text{font-size:16px}
@media print{.page-guide{break-before:page}}
"""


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
