"""Turn a raw recorded event into a readable step sentence."""
from . import privacy


def _b(label: str) -> str:
    label = (label or "").strip().replace("*", "")
    return f"**{label}**" if label else "the highlighted element"


def describe(ev: dict) -> str:
    kind = ev.get("kind")
    t = ev.get("target") or {}
    label = t.get("label", "")
    role = t.get("role", "")
    if kind == "navigate":
        title = ev.get("page_title") or ev.get("url") or "the page"
        return f"Go to **{title.replace('*', '')}**"
    if kind == "type":
        field = _b(label)
        if t.get("field_type") == "password":
            s = f"Enter your password in {field}"
        elif ev.get("value") and not privacy.keep_out_of_text(str(ev["value"])):
            s = f"Type `{ev['value'].replace('`', '')}` into {field}"
        else:
            s = f"Fill in {field}"
        if ev.get("pressed_enter"):
            s += " and press **Enter**"
        return s
    if kind == "select":
        value = str(ev.get("value") or "").replace("*", "").strip()
        return f"Select **{value}** from {_b(label)}" if value else f"Choose an option from {_b(label)}"
    if kind == "key":
        return f"Press **{ev.get('value', 'Enter')}**"
    if kind == "drag":
        drop = t.get("drop") or {}
        to = (drop.get("label") or "").strip().replace("*", "")
        return f"Drag {_b(label)} onto **{to}**" if to else f"Drag {_b(label)}"
    if kind == "scroll":
        way = "up" if ev.get("value") == "up" else "down"
        where = f" in {_b(label)}" if label else ""
        anchor = (ev.get("anchor") or "").strip().replace("*", "")
        return f"Scroll {way}{where} to **{anchor}**" if anchor else f"Scroll {way}{where}"
    if t.get("button") == "right":
        return f"Right-click {_b(label)}"
    # click
    if role in ("checkbox", "switch"):
        verb = "Uncheck" if t.get("checked") else "Check"
        return f"{verb} {_b(label)}"
    if role == "radio":
        return f"Select {_b(label)}"
    if role == "tab":
        return f"Open the {_b(label)} tab"
    if role == "field":
        return f"Click the {_b(label)} field"
    if role == "menuitem":
        return f"Choose {_b(label)}"
    return f"Click {_b(label)}"
