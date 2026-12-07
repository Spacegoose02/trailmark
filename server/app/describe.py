"""Turn a raw recorded event into a readable step sentence."""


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
        elif ev.get("value"):
            s = f"Type `{ev['value'].replace('`', '')}` into {field}"
        else:
            s = f"Fill in {field}"
        if ev.get("pressed_enter"):
            s += " and press **Enter**"
        return s
    if kind == "select":
        return f"Select **{(ev.get('value') or '').replace('*', '')}** from {_b(label)}"
    if kind == "key":
        return f"Press **{ev.get('value', 'Enter')}**"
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
