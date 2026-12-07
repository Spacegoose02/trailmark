# Trailmark

Record a task once and get a step-by-step how-to guide with screenshots, ready to send to someone new.

- **Windows app** (`Trailmark.exe`): sits in the tray and records clicks and typing in *any* Windows program.
- **Browser extension** (Chrome / Edge): records web apps, with exact button and field names from the page.
- **Server** (Docker, self-hosted): stores guides, hosts the editor and shareable guide links, and runs a local AI model on your GPU to clean up the step text.

```
 Windows app ─┐                    ┌─ Editor  (http://server:8080/app/)
              ├──► Trailmark server├─ Share links (/g/<id>) → PDF, HTML, Markdown
 Extension ───┘        │           
                       └──► Ollama on your GPU (or the Claude API)
```

## 1. Deploy the server (Debian + CasaOS + NVIDIA GPU)

### 1a. Give the VM or LXC the GPU (Proxmox)

The RTX A2000 has to be visible inside the Debian guest before Docker can use it.

**If Debian runs in a VM (PCI passthrough):**
1. In the Proxmox host BIOS, enable VT-d / AMD-Vi (IOMMU).
2. On the host, add `intel_iommu=on iommu=pt` (or `amd_iommu=on iommu=pt`) to `GRUB_CMDLINE_LINUX_DEFAULT` in `/etc/default/grub`, run `update-grub`, and add `vfio vfio_iommu_type1 vfio_pci` to `/etc/modules`. Reboot.
3. In the VM's **Hardware** tab: **Add → PCI Device**, pick the A2000, tick **All Functions** and **PCI-Express** (machine type q35).
4. Inside the VM, install the NVIDIA driver (`sudo apt install nvidia-driver firmware-misc-nonfree` from `non-free`), reboot, and check `nvidia-smi`.

**If Debian runs in an LXC:** install the NVIDIA driver on the Proxmox host, then pass `/dev/nvidia0`, `/dev/nvidiactl`, `/dev/nvidia-uvm` and `/dev/nvidia-uvm-tools` into the container (`dev0: /dev/nvidia0` etc. in `/etc/pve/lxc/<id>.conf`), and install the *same* driver version inside the LXC with `--no-kernel-module`. `nvidia-smi` must work inside the LXC.

### 1b. NVIDIA Container Toolkit (inside Debian)

```bash
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
  | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
  | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
sudo apt update && sudo apt install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker
docker run --rm --gpus all ubuntu nvidia-smi   # should list the A2000
```

### 1c. Start Trailmark

```bash
git clone https://github.com/Spacegoose02/trailmark.git && cd trailmark
cp .env.example .env        # optional: set TRAILMARK_PUBLIC_URL, model, port
docker compose up -d --build
docker logs trailmark       # prints your access token on first start
```

The first start downloads the AI model (about 7 GB), so AI polish works a few minutes later. Data lives in `/DATA/AppData/trailmark/` (the CasaOS convention), so back that folder up.

Open `http://<server-ip>:8080/` and sign in with the token. The app also appears on the CasaOS dashboard. You can instead paste `docker-compose.yml` into **CasaOS → + → Install a customized app → Import**, but that can't build from source, so the `git clone` route above is simpler.

**Reaching it from outside your network:** put it behind HTTPS (Nginx Proxy Manager, Caddy or a Cloudflare Tunnel) and set `TRAILMARK_PUBLIC_URL=https://guides.yourdomain` so share links use that address. Guide links are unguessable but public to anyone who has them. Editing and recording need the token.

### Settings (`.env`)

| Variable | Default | What it does |
|---|---|---|
| `TRAILMARK_TOKEN` | auto-generated | Access token for the editor, Windows app and extension |
| `TRAILMARK_PUBLIC_URL` | empty | Base URL used in share links |
| `TRAILMARK_PORT` | `8080` | Host port |
| `TRAILMARK_AI` | `ollama` | `ollama`, `claude` or `none` |
| `OLLAMA_MODEL` | `gemma4:e4b` | Any Ollama model. Change it and run `docker compose up -d` again to pull it |
| `TRAILMARK_AI_VISION` | `true` | Send each step's screenshot to the model (needs a vision model) |
| `ANTHROPIC_API_KEY` / `CLAUDE_MODEL` | empty / `claude-sonnet-5-5` | Use Claude instead of the local model |

**Models for an 8 GB card (RTX A2000):** `gemma4:e4b` (default; reads screenshots, ~6.6 GB) or `qwen3:8b` (text only, better writing; set `TRAILMARK_AI_VISION=false`). Smaller and faster: `gemma4:e2b`.

## 2. Install the Windows app

1. Download `Trailmark.exe` from the repo's **Actions → Build Windows recorder** run (artifact), or from **Releases** once a `v*` tag is pushed.
2. Run it. Windows SmartScreen may warn because the exe isn't code-signed: **More info → Run anyway**.
3. In the settings window, enter the server URL (`http://<server-ip>:8080`) and token, then **Test connection**.
4. Press **Ctrl+Alt+R** (or click the tray icon), name the task, and do it. Press **Ctrl+Alt+R** again to stop: the guide opens in the editor.

Ctrl+Alt+P pauses. Passwords are never recorded, and you can turn off recording of typed text in Settings. Settings live in `%APPDATA%\Trailmark\config.json`.

To build it yourself: `pip install -r windows/requirements.txt pyinstaller` then `pyinstaller --onefile --windowed --name Trailmark --icon windows/icon.ico windows/trailmark_recorder.py`.

## 3. Install the browser extension (optional, for web apps)

1. Open `chrome://extensions` (or `edge://extensions`) and turn on **Developer mode**.
2. **Load unpacked** → choose the `extension/` folder.
3. In the options page that opens, enter the server URL and token, and **Test connection**.
4. Click the Trailmark icon → name the task → **Start recording**. **Alt+Shift+R** starts and stops.

## 4. Edit and share

In the editor you can rewrite any step, add tips, drag to reorder, delete steps, hide a highlight, and click **✨ Polish with AI** to have the model rewrite every step and write a title and summary (**Undo** puts it back). **Copy link** gives a read-only page for new people, which also offers **Save as PDF**, **Download HTML** (one self-contained file) and **Markdown** (zip with images).

## 5. Mirror this repo to git.sgiu.net

On the Gitea/Forgejo server: **+ → New Migration → GitHub**, URL `https://github.com/Spacegoose02/trailmark`, paste a GitHub fine-grained token with read-only *Contents* access, tick **This repository will be a mirror**, owner `underwood02`, private. It re-syncs every 8 hours by default.

## Development

```bash
cd server && pip install -r requirements.txt
TRAILMARK_DATA=./data TRAILMARK_TOKEN=dev uvicorn app.main:app --reload --port 8080
```

API docs: `http://localhost:8080/api/docs`. Recorders post raw events to `POST /api/guides/{id}/steps` (`event` JSON + `screenshot` JPEG). The server writes the step text, merges "click a field" + "type into it" into one step, and draws the highlight.
