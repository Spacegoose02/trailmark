"""What the API sends back, for the API spec (/api/openapi.json).

These models only document the responses. The endpoints return plain dicts and FastAPI doesn't filter them, so when
you add a field to a response, add it here too (test_ai_access.py compares the main ones).
"""
from typing import Any, Literal

from pydantic import BaseModel, Field

ERRORS = {
    400: "Something in the request is wrong. `detail` says what.",
    401: "No sign-in, or the token or API key is wrong, expired or revoked.",
    403: "You are signed in, but your account or API key isn't allowed to do this.",
    404: "It doesn't exist, or it is private to someone else.",
    409: "It conflicts with the current state.",
    410: "The link has expired or was already used.",
    429: "Too many wrong passwords. Wait a few minutes.",
    502: "The other service returned an error.",
}


class Error(BaseModel):
    detail: str


def returns(model: Any, *errors: int, signed_in: bool = True) -> dict:
    """The `responses` of an endpoint: the shape of a 200, and the errors to expect."""
    codes = sorted({*errors, *((401, 403) if signed_in else ())})
    return {200: {"model": model}, **{c: {"model": Error, "description": ERRORS[c]} for c in codes}}


class Ok(BaseModel):
    ok: bool


class PasswordChanged(Ok):
    signed_out: int = Field(description="How many other devices were signed out")


# ---------- Accounts ----------

class User(BaseModel):
    id: str | None = Field(description="Null for the server key")
    username: str
    display_name: str
    team: str
    is_admin: bool
    disabled: bool
    has_password: bool
    system: bool = Field(description="True for the server key, which is not a person")
    invite_pending: bool


class Device(BaseModel):
    id: str
    name: str
    created_at: float
    last_used_at: float | None


class Me(User):
    devices: list[Device]


class SetupStatus(BaseModel):
    setup_needed: bool


class SignedIn(BaseModel):
    user: User
    token: str = Field(description="Send this as `Authorization: Bearer <token>`")


class Invited(BaseModel):
    username: str
    display_name: str


class InviteLink(BaseModel):
    invite_url: str


class UserInvited(InviteLink):
    user: User


class ApiKey(BaseModel):
    id: str
    name: str
    access: Literal["read", "draft", "write"]
    hint: str = Field(description="The last 4 characters of the key")
    created_at: float
    expires_at: float | None
    last_used_at: float | None
    expired: bool


class NewApiKey(ApiKey):
    key: str = Field(description="The key itself. It is shown only this once")


# ---------- Guides ----------

class Box(BaseModel):
    """Fractions (0 to 1) of the original image."""
    x: float
    y: float
    w: float
    h: float


class Step(BaseModel):
    id: str
    guide_id: str
    position: float
    kind: str = Field(description="click, type, select, key, navigate, drag, scroll, or note for a written step")
    text: str = Field(description="**bold** marks on-screen labels and `code` marks typed values")
    tip: str
    highlight: bool
    target: dict = Field(description="The recorded element. Can hold labels that the step text no longer shows")
    click_x: float | None
    click_y: float | None
    vw: float | None
    vh: float | None
    url: str = Field(description="The full address of the recorded page. Can hold private values")
    page_title: str
    has_shot: bool
    created_at: float
    shot_id: str = Field(description="Changes when the picture is replaced")
    redactions: list[Box]
    annotations: list[dict]
    crop: Box | None


class StepWithImage(Step):
    image_url: str | None = Field(description="The screenshot, with blurred areas already blurred")


class StepAdded(BaseModel):
    step: Step
    merged: bool = Field(description="True if the event updated the previous step instead of adding one")


class Person(BaseModel):
    id: str
    display_name: str


class RackyState(BaseModel):
    note_id: str | None
    url: str | None
    public_url: str | None
    synced_at: float | None
    error: str | None
    pending: bool


class Translation(BaseModel):
    id: str
    language: str
    share_url: str


class Source(BaseModel):
    id: str
    title: str
    share_url: str
    stale: bool = Field(description="True if the original changed after this translation was made")


class GuideBase(BaseModel):
    id: str
    share_id: str
    title: str
    description: str
    start_url: str
    created_at: float
    updated_at: float
    owner_id: str | None
    library: Literal["private", "shared"]
    team: str
    folder: str
    source_id: str | None
    language: str
    translated_at: float | None
    share_url: str = Field(description="Anyone with this link can read the guide")
    markdown_url: str = Field(description="The guide as plain Markdown, for anyone with the link")
    is_mine: bool
    link_on: bool = Field(description="False while the share link is turned off")
    review_days: int = Field(description="Ask for a check every so many days. 0 means never")
    review_due: float | None = Field(description="When the next check is due")
    reviewed_at: float | None
    check_due: bool = Field(description="True once the check date has passed")


class GuideSummary(GuideBase):
    step_count: int
    owner_name: str | None
    match_text: str | None = Field(description="The first step that mentions the first search word")
    views: int
    cover_step: str | None
    cover_url: str | None


class Guide(GuideBase):
    steps: list[StepWithImage]
    owner: Person | None
    can_delete: bool
    can_manage_link: bool
    recorded_by: str | None = Field(description="Who recorded it, if an admin handed it to someone else")
    reviewed_by: str | None = Field(description="Who last checked it")
    downloads: dict[str, str] = Field(description="Signed addresses that work without signing in for one to two days, "
                                                  "also with the link off: view, pdf, export.docx, export.html, "
                                                  "export.md.zip")
    embed_url: str
    racky: RackyState | None
    translations: list[Translation]
    source: Source | None


class TrashedGuide(BaseModel):
    id: str
    title: str
    library: Literal["private", "shared"]
    owner_id: str | None
    owner_name: str | None
    step_count: int
    deleted_at: float
    deleted_by_name: str | None
    expires_at: float = Field(description="When it is removed for good")
    is_mine: bool


class Trash(BaseModel):
    days: float
    guides: list[TrashedGuide]


class Owned(BaseModel):
    private: int
    shared: int
    trash: int
    pages: int


class HandedOver(BaseModel):
    moved: Owned
    to: User


class ViewDay(BaseModel):
    day: str
    views: int


class Stats(BaseModel):
    total: int
    last_30_days: int
    days: list[ViewDay]


class Version(BaseModel):
    id: str
    created_at: float
    reason: str
    by: str | None
    title: str
    step_count: int
    steps: list[str]


class Comment(BaseModel):
    id: str
    guide_id: str
    step_id: str | None
    user_id: str | None
    body: str
    resolved: bool
    created_at: float
    author: str | None


class MyComment(Comment):
    is_mine: bool


class FoundBox(Box):
    reason: str
    text: str


class StepBoxes(BaseModel):
    step_id: str
    boxes: list[FoundBox]


class Suggestions(BaseModel):
    steps: list[StepBoxes]
    total: int


class Page(BaseModel):
    id: str
    share_id: str
    title: str
    description: str
    owner_id: str | None
    library: Literal["private", "shared"]
    items: list[dict]
    created_at: float
    updated_at: float
    share_url: str
    is_mine: bool
    can_delete: bool
    link_on: bool
    can_manage_link: bool


class PageSummary(Page):
    owner_name: str | None
    guide_count: int


# ---------- Server ----------

class AI(BaseModel):
    provider: str
    model: str | None
    vision: bool
    concurrency: int


class Ping(BaseModel):
    ok: bool
    app: str
    ai: AI
    user: User
    access: Literal["full", "read", "draft", "write"] = Field(description="full for a sign-in, or the API key's access")


class Job(BaseModel):
    """A background AI job. Polish also has `before` (the old text), translation has `source_id` and `language`."""
    id: str
    guide_id: str
    status: Literal["queued", "running", "done", "error"]
    done: int
    total: int
    error: str | None
    ended: float | None
    others: int = Field(description="Other guides sharing the AI right now")


class RackyInfo(BaseModel):
    enabled: bool
    url: str | None
    notebook: str | None
    auto_sync: bool


class Integrations(BaseModel):
    racky: RackyInfo
    ai: AI


class Privacy(BaseModel):
    ocr: bool
    auto: bool


class WindowsDownload(BaseModel):
    url: str
    from_server: bool
    size: int | None
    portable_url: str
    portable_from_server: bool


class ExtensionDownload(BaseModel):
    url: str
    version: str | None


class Downloads(BaseModel):
    server_url: str
    windows: WindowsDownload
    extension: ExtensionDownload | None
