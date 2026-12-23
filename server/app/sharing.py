"""What a share link may say about the page a step was recorded on.

Guide me needs an address to open and a button to point at. Anyone with the link can read both, so addresses lose
sign-in details and secrets, and a button's recorded name is left out once the step's text no longer shows it.
"""
import re
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

from .privacy import PATTERNS

SECRET_NAME = re.compile(
    r"token|secret|passw|pwd|session|(^|[_.-])(sid|sig|key|auth|code|otp|pin|jwt|nonce|state|ticket|hash|hmac|email|"
    r"phone|user|username|login|invite|assertion)$|api_?key|signature|credential|authorization|samlresponse|relaystate",
    re.I)
OPAQUE = re.compile(r"^(?=.*\d)(?=.*[A-Za-z])[\w.~+/=-]{20,}$")  # long, letters and digits mixed: likely a key
UUID = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", re.I)  # record ids, needed to open the page


def _private(name: str, value: str) -> bool:
    if SECRET_NAME.search(name):
        return True
    if UUID.match(value):
        return False
    return bool(OPAQUE.match(value)) or any(rx.search(value) for reason, rx in PATTERNS if reason != "long number")


def _clean_params(qs: str) -> str:
    pairs = parse_qsl(qs, keep_blank_values=True)
    kept = [(k, v) for k, v in pairs if not _private(k, v)]
    return qs if len(kept) == len(pairs) else urlencode(kept)


def _clean_fragment(frag: str) -> str:
    """Apps keep routes after the # (#/users?id=4), and sign-in pages put tokens there (#access_token=...)."""
    route, q, params = frag.partition("?")
    if not q and "=" in route:
        return _clean_params(route)
    params = _clean_params(params)
    return f"{route}?{params}" if params else route


def public_address(url: str | None) -> str:
    try:
        u = urlsplit(url or "")
        if u.scheme not in ("http", "https"):
            return url or ""
        host = u.netloc.rpartition("@")[2]  # no user:password@
        return urlunsplit((u.scheme, host, u.path, _clean_params(u.query), _clean_fragment(u.fragment)))
    except ValueError:
        return ""


def _plain(s: str) -> str:
    return re.sub(r"\s+", " ", unquote(s or "").replace("*", "").replace("`", "")).strip().rstrip("…").lower()


def public_target(step: dict) -> dict:
    """The recorded element, without a name the author has taken out of the step."""
    t = step.get("target") or {}
    out = {k: t[k] for k in ("selector", "label", "role", "tag") if t.get(k)}
    label = _plain(out.get("label", ""))
    if label and label not in _plain(f"{step.get('text')} {step.get('tip')}"):
        del out["label"]
        # Without the name, only an id is sure to find the right element; a position could point at the wrong one.
        if not re.match(r"^#[\w-]+$", out.get("selector", "")):
            out.pop("selector", None)
    return out
