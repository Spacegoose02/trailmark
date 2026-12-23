"""Swappable AI providers. Ollama (local GPU) by default, Claude optional."""
import asyncio
import base64
import json
import os
import re

import httpx

PROVIDER = os.environ.get("TRAILMARK_AI", "ollama").lower()          # ollama | claude | none
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://ollama:11434").rstrip("/")
OLLAMA_MODEL = os.environ.get("OLLAMA_MODEL", "gemma4:e4b")
USE_VISION = os.environ.get("TRAILMARK_AI_VISION", "true").lower() in ("1", "true", "yes")
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5")
TIMEOUT = float(os.environ.get("TRAILMARK_AI_TIMEOUT", "300"))
# How many model calls run at once. One GPU with 8 GB fits one at a time; asyncio's semaphore is first-come,
# first-served, and polish takes it per step, so several people's guides take turns step by step.
CONCURRENCY = max(1, int(os.environ.get("TRAILMARK_AI_CONCURRENCY", "1")))
_gpu = asyncio.Semaphore(CONCURRENCY)


class AIError(Exception):
    pass


def info() -> dict:
    model = {"ollama": OLLAMA_MODEL, "claude": CLAUDE_MODEL}.get(PROVIDER)
    return {"provider": PROVIDER, "model": model, "vision": USE_VISION and PROVIDER != "none",
            "concurrency": CONCURRENCY}


async def chat(system: str, user: str, images: list[bytes] | None = None) -> str:
    async with _gpu:
        return await _chat(system, user, images)


async def _chat(system: str, user: str, images: list[bytes] | None = None) -> str:
    images = images if USE_VISION else None
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        if PROVIDER == "ollama":
            msg = {"role": "user", "content": user}
            if images:
                msg["images"] = [base64.b64encode(i).decode() for i in images]
            r = await client.post(f"{OLLAMA_URL}/api/chat", json={
                "model": OLLAMA_MODEL, "stream": False, "format": "json",
                "options": {"temperature": 0.2},
                "messages": [{"role": "system", "content": system}, msg]})
            if r.status_code != 200:
                raise AIError(f"Ollama error {r.status_code}: {r.text[:300]}")
            return r.json()["message"]["content"]
        if PROVIDER == "claude":
            if not ANTHROPIC_API_KEY:
                raise AIError("ANTHROPIC_API_KEY is not set")
            content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                    "data": base64.b64encode(i).decode()}} for i in (images or [])]
            content.append({"type": "text", "text": user})
            r = await client.post("https://api.anthropic.com/v1/messages", headers={
                "x-api-key": ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01",
                "content-type": "application/json"}, json={
                "model": CLAUDE_MODEL, "max_tokens": 1024, "system": system,
                "messages": [{"role": "user", "content": content}]})
            if r.status_code != 200:
                raise AIError(f"Claude API error {r.status_code}: {r.text[:300]}")
            return "".join(b.get("text", "") for b in r.json()["content"])
    raise AIError("AI is turned off (TRAILMARK_AI=none)")


def parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise AIError(f"Model did not return JSON: {text[:200]}")
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise AIError(f"Model returned invalid JSON: {e}")


STEP_SYSTEM = """You write steps for internal how-to guides that onboard new team members.
Rewrite the DRAFT step as one short, friendly, imperative sentence (max ~20 words).
Rules:
- Wrap on-screen labels (buttons, links, fields, menus) in **double asterisks**.
- Keep any typed value in `backticks` exactly as given. Never reveal passwords.
- Describe only the action in the draft. Do not invent extra actions.
- If a screenshot is attached, you may use it to say where the element is (e.g. "in the top-right menu").
- "tip" is optional: one short sentence of genuinely useful context, otherwise "".
- If a TIP is given, a person wrote it and it is kept as it is: reply with "" for "tip" and don't repeat it in "text".
Reply with JSON only: {"text": "...", "tip": "..."}"""

GUIDE_SYSTEM = """You title and summarise internal how-to guides for new team members.
Given the numbered steps, reply with JSON only:
{"title": "<task-focused title, max 8 words, e.g. 'Create a new invoice in Billing'>",
 "summary": "<1-2 sentences: what the reader will accomplish and when they'd need it>"}"""


async def polish_step(step: dict, prev_text: str, next_text: str, image: bytes | None) -> dict:
    t = step.get("target") or {}
    user = (f"Page: {step.get('page_title') or ''} ({step.get('url') or ''})\n"
            f"Element: tag={t.get('tag', '')} role={t.get('role', '')} label={t.get('label', '')!r}\n"
            f"Previous step: {prev_text or '(none)'}\nNext step: {next_text or '(none)'}\n"
            f"DRAFT: {step['text']}" + (f"\nTIP: {step['tip']}" if step.get("tip") else ""))
    out = parse_json(await chat(STEP_SYSTEM, user, [image] if image else None))
    text = str(out.get("text") or "").strip() or step["text"]
    return {"text": text, "tip": step.get("tip") or str(out.get("tip") or "").strip()}


async def title_guide(steps: list[dict]) -> dict:
    listing = "\n".join(f"{i + 1}. {s['text']}" for i, s in enumerate(steps))
    out = parse_json(await chat(GUIDE_SYSTEM, listing))
    return {"title": str(out.get("title") or "").strip(), "summary": str(out.get("summary") or "").strip()}


TRANSLATE_SYSTEM = """You translate steps of internal how-to guides into {language}.
Rules:
- Translate naturally, as a native {language} speaker would write instructions.
- Text inside **double asterisks** is an on-screen label in the app. Keep it exactly as written, with the asterisks,
  because the app itself is not translated.
- Keep anything in `backticks` exactly as written.
- "labels" are short notes drawn on the screenshot: translate them too, same order.
Reply with JSON only: {{"text": "...", "tip": "...", "labels": ["..."]}}"""

TRANSLATE_TITLE_SYSTEM = """You translate the title and summary of an internal how-to guide into {language}.
Keep text inside **double asterisks** and `backticks` exactly as written.
Reply with JSON only: {{"title": "...", "summary": "..."}}"""


async def translate_step(step: dict, language: str) -> dict:
    labels = [a.get("text", "") for a in step.get("annotations") or [] if a.get("type") == "text"]
    user = json.dumps({"text": step["text"], "tip": step.get("tip") or "", "labels": labels}, ensure_ascii=False)
    out = parse_json(await chat(TRANSLATE_SYSTEM.format(language=language), user))
    got = out.get("labels") if isinstance(out.get("labels"), list) else []
    return {"text": str(out.get("text") or "").strip() or step["text"],
            "tip": str(out.get("tip") or "").strip() if step.get("tip") else "",
            "labels": [str(got[i]) if i < len(got) and got[i] else labels[i] for i in range(len(labels))]}


async def translate_title(title: str, summary: str, language: str) -> dict:
    user = json.dumps({"title": title, "summary": summary}, ensure_ascii=False)
    out = parse_json(await chat(TRANSLATE_TITLE_SYSTEM.format(language=language), user))
    return {"title": str(out.get("title") or "").strip() or title,
            "summary": str(out.get("summary") or "").strip() if summary else ""}
