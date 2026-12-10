"""Export a guide as a Word document (.docx)."""
import io
import re

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ACCENT = RGBColor(0xF2, 0x5C, 0x2A)


def _runs(par, text: str):
    """Add text to a paragraph, turning **labels** bold and `values` into monospace."""
    for part in re.split(r"(\*\*.+?\*\*|`.+?`)", text or ""):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            par.add_run(part[2:-2]).bold = True
        elif part.startswith("`") and part.endswith("`"):
            r = par.add_run(part[1:-1])
            r.font.name = "Consolas"
            r._element.rPr.rFonts.set(qn("w:eastAsia"), "Consolas")
        else:
            par.add_run(part)


def _shade(par, hex_fill: str):
    ppr = par._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    ppr.append(shd)


def render_docx(guide: dict, img_file) -> bytes:
    """img_file(step) -> Path of the screenshot to include (already blurred), or None."""
    doc = Document()
    st = doc.styles["Normal"]
    st.font.name = "Calibri"
    st.font.size = Pt(11)
    sec = doc.sections[0]
    sec.left_margin = sec.right_margin = Inches(0.9)
    width = sec.page_width - sec.left_margin - sec.right_margin

    brand = doc.add_paragraph()
    r = brand.add_run("HOW-TO GUIDE")
    r.bold, r.font.size, r.font.color.rgb = True, Pt(9), ACCENT
    doc.add_heading(guide["title"], level=0)
    if guide.get("description"):
        _runs(doc.add_paragraph(), guide["description"])

    for i, s in enumerate(guide["steps"], 1):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(14)
        p.paragraph_format.keep_with_next = True
        n = p.add_run(f"{i}.  ")
        n.bold, n.font.color.rgb = True, ACCENT
        _runs(p, s["text"])
        for run in p.runs:
            run.font.size = Pt(12)
        if s.get("tip"):
            t = doc.add_paragraph()
            t.paragraph_format.left_indent = Inches(0.3)
            t.paragraph_format.keep_with_next = True
            tr = t.add_run("Tip: ")
            tr.bold = True
            _runs(t, s["tip"])
            _shade(t, "FFF6F2")
        f = img_file(s)
        if f:
            pic = doc.add_paragraph()
            pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
            pic.add_run().add_picture(str(f), width=width)
    foot = doc.add_paragraph()
    foot.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fr = foot.add_run("Made with Trailmark")
    fr.font.size, fr.font.color.rgb = Pt(9), RGBColor(0x66, 0x70, 0x85)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
