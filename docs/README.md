# Trailmark docs

| Guide | What it covers |
|---|---|
| [Getting started](getting-started.md) | Your first guide: set up, invite, install the extension, record, tidy up, share |
| [Server setup](server-setup.md) | Proxmox GPU passthrough, NVIDIA toolkit, Docker Compose on CasaOS, the T1000, settings, HTTPS |
| [Accounts and libraries](accounts.md) | First admin, inviting people, private and shared libraries, teams, devices |
| [Windows app](windows-app.md) | Installing (`TrailmarkSetup.exe`), signing in, if Windows deletes it, whole screen / one app / region, hotkeys, privacy |
| [Browser extension](extension.md) | Loading the extension in Chrome/Edge, what gets recorded (iframes, web components, drags, scrolling, shortcuts), blur before capture, Guide me |
| [Editing and sharing](editing-and-sharing.md) | Search and folders, the editor, find private info, drawing and crop, comments, history, AI polish, translation, share links, embeds, Word/PDF/HTML/Markdown, Pages |
| [Racky integration](racky.md) | Publishing guides to Racky notes and doc sites, sync, conflicts |
| [Troubleshooting](troubleshooting.md) | Common problems with sign-in, recording, the AI, Guide me and the Windows app |
| [AI assistants](ai-assistants.md) | Connecting Claude or another assistant, API keys and what each can do, Markdown links |
| [API](api.md) | Endpoints for recorders and scripts |
| [Dev log](devlog.md) | What was built when, decisions, bugs found and fixed |

Example output: [example-guide.pdf](example-guide.pdf) (a guide exported to PDF).

All screenshots in these docs were taken from the real app, recording two made-up internal tools ("Harbor HR" and
the "Harbor IT Service Desk") with the extension. One script retakes them all when the UI changes:
`docs/screenshots/run.sh` (see [screenshots/README.md](screenshots/README.md)). The Racky screenshots and the Windows
app are the exceptions: they need Racky and a real Windows PC.
