# Trailmark

Record a task once and get a step-by-step how-to guide with screenshots, ready for someone new.

![A shared guide](docs/images/share-page.png)

- **Windows app** (`Trailmark.exe`): a tray app that records clicks and typing in *any* Windows program: the whole
  screen, one app window, or a region you draw. Private info is blurred on your PC before a screenshot is sent.
- **Browser extension** (Chrome / Edge): records web apps with exact button and field names, including inside
  iframes and web components: clicks, right-clicks, typing, shortcuts, drags, scrolling, Back/Forward and tab
  switches. Private info is blurred on the page before each screenshot is taken.
- **Server** (Docker, self-hosted): stores guides, hosts the editor and share links, and runs a local AI model on
  your GPU to clean up the wording.
- **Racky**: publish guides as Racky notes and doc-site pages, kept in sync.
- **Accounts**: everyone signs in with their own account; private "My guides" plus one shared library, with team tags.
- **Privacy**: **Find private info** spots emails, phone and ID numbers, IP addresses and names in screenshots
  (OCR on your server) and blurs them; blur by hand too; passwords are never recorded.
- **Editing**: arrows, boxes, text labels and crop on screenshots; comments; full version history; AI polish and
  AI translation into linked copies.
- **Finding and sharing**: search every step, folders, view counts, Word/PDF/HTML/Markdown, embeds for wikis, and
  **Pages** that gather several guides into one document. Share links can be turned off or replaced.
- **Upkeep**: "check this guide again" reminders, a trash for deleted guides, and handing a leaver's guides to a
  colleague.
- **AI assistants**: Claude and other assistants can search, read and draft guides over MCP, with API keys you can
  limit to read-only.
- **Guide me**: with the extension, a guide plays over the real web app and points at each thing to click.

```
 Windows app ─┐                     ┌─ Editor (/app/)
              ├─► Trailmark server ─┼─ Share links (/g/…) → PDF · HTML · Markdown
 Extension ───┘        │            └─ Racky notes and doc sites
                       └─► Ollama on your GPU (or the Claude API)
```

## Quick start

On the Debian/CasaOS box (GPU passthrough and NVIDIA toolkit first, see [server setup](docs/server-setup.md)):

```bash
git clone https://github.com/Spacegoose02/trailmark.git && cd trailmark
cp .env.example .env
docker compose up -d --build
docker logs trailmark        # prints the one-time setup key on first start
```

On [SGIU Procyon](https://github.com/Spacegoose02/procyon), install Trailmark from the App Store instead. It uses the
prebuilt image `ghcr.io/spacegoose02/trailmark`, which is published from `main`.

Open `http://<server-ip>:8080/`, paste the setup key to create your admin account, invite your team from **People**
([accounts](docs/accounts.md)), then install a recorder and sign in to it. Everyone can get both from
**Get the recorder** in the app, which also shows the server URL to enter:
- **Windows:** `TrailmarkSetup.exe`, the latest release. Installs per user with no admin rights ([details](docs/windows-app.md)).
- **Chrome/Edge:** the extension as a zip to unzip and load unpacked ([details](docs/extension.md)).

Record with **Ctrl+Alt+R** (Windows app) or **Alt+Shift+R** (extension). Stopping opens the guide in the editor.

![Editor](docs/images/editor.png)

## Docs

| | |
|---|---|
| [Getting started](docs/getting-started.md) | From a fresh server to a shared guide, step by step |
| [Server setup](docs/server-setup.md) | Proxmox GPU passthrough, NVIDIA toolkit, Compose on CasaOS, settings, HTTPS |
| [Accounts and libraries](docs/accounts.md) | First admin, invites, My guides and Shared, teams, devices |
| [Windows app](docs/windows-app.md) | Install, sign in, whole screen / one app / region, hotkeys, privacy |
| [Browser extension](docs/extension.md) | Install, record web apps (iframes, drags, scrolling, shortcuts), blur before capture, Guide me |
| [Editing and sharing](docs/editing-and-sharing.md) | Search and folders, editor, find private info, drawing, comments, history, AI polish and translation, share links, embeds, Word / PDF / HTML / Markdown, Pages |
| [Racky integration](docs/racky.md) | Publish to Racky notes and doc sites |
| [Troubleshooting](docs/troubleshooting.md) | Sign-in, recording, AI, Guide me and Windows app problems |
| [AI assistants](docs/ai-assistants.md) | Connect Claude or another assistant, API keys and what each can do, Markdown links |
| [API](docs/api.md) | For recorders and scripts |
| [Dev log](docs/devlog.md) | What was built, decisions, bugs found and fixed |

## Mirror to git.sgiu.net

On the Forgejo server: **+ → New Migration → GitHub**, URL `https://github.com/Spacegoose02/trailmark`, a GitHub
fine-grained token with read-only *Contents* access, tick **This repository will be a mirror**, owner `underwood02`,
private. It re-syncs every 8 hours by default.

## Development

```bash
cd server
pip install -r requirements.txt -r requirements-dev.txt
pytest                                        # tests
TRAILMARK_DATA=./data TRAILMARK_TOKEN=dev uvicorn app.main:app --reload --port 8080
```
