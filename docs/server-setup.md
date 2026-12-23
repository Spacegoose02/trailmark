# Server setup

Trailmark runs as two containers: the **Trailmark server** (guides, editor, share links) and **Ollama** (the local
AI model on your GPU). Target setup: Debian with CasaOS, in a Proxmox VM or LXC, with an NVIDIA T1000 (8 GB).

## 1. Give Debian the GPU (Proxmox)

**Debian in a VM (PCI passthrough)**
1. Proxmox host BIOS: enable VT-d (Intel) or AMD-Vi / IOMMU (AMD).
2. Host: in `/etc/default/grub` add `intel_iommu=on iommu=pt` (or `amd_iommu=on iommu=pt`) to
   `GRUB_CMDLINE_LINUX_DEFAULT`, run `update-grub`, add `vfio`, `vfio_iommu_type1`, `vfio_pci` to `/etc/modules`, reboot.
3. VM → **Hardware → Add → PCI Device** → the T1000, tick **All Functions** and **PCI-Express** (machine type q35).
4. In the VM: enable the `non-free non-free-firmware` components, `sudo apt install nvidia-driver firmware-misc-nonfree`,
   reboot, and check `nvidia-smi` lists the card.

**Debian in an LXC**
1. Install the NVIDIA driver on the Proxmox host (`nvidia-smi` works on the host).
2. In `/etc/pve/lxc/<id>.conf` pass the devices through:
   ```
   lxc.cgroup2.devices.allow: c 195:* rwm
   lxc.cgroup2.devices.allow: c 509:* rwm
   lxc.mount.entry: /dev/nvidia0 dev/nvidia0 none bind,optional,create=file
   lxc.mount.entry: /dev/nvidiactl dev/nvidiactl none bind,optional,create=file
   lxc.mount.entry: /dev/nvidia-uvm dev/nvidia-uvm none bind,optional,create=file
   lxc.mount.entry: /dev/nvidia-uvm-tools dev/nvidia-uvm-tools none bind,optional,create=file
   ```
   (check the major numbers with `ls -l /dev/nvidia*` on the host).
3. Inside the LXC install the **same driver version** with `--no-kernel-module`. `nvidia-smi` must work inside.

## 2. NVIDIA Container Toolkit (inside Debian)

```bash
curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | sudo gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
  | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
  | sudo tee /etc/apt/sources.list.d/nvidia-container-toolkit.list
sudo apt update && sudo apt install -y nvidia-container-toolkit
sudo nvidia-ctk runtime configure --runtime=docker && sudo systemctl restart docker
docker run --rm --gpus all ubuntu nvidia-smi   # must list the T1000
```

## 3. Start Trailmark

```bash
git clone https://github.com/Spacegoose02/trailmark.git && cd trailmark
cp .env.example .env      # edit: TRAILMARK_PUBLIC_URL, model, Racky
docker compose up -d --build
docker logs trailmark     # first start prints the setup key
```

- Data: `/DATA/AppData/trailmark/data` (guides, screenshots, accounts, `token.txt`) and `/DATA/AppData/trailmark/ollama` (models).
  Back up the first one.
- The first start downloads the model (about 6.6 GB for `gemma4:e4b`), so AI polish works a few minutes later.
  Watch it with `docker logs -f trailmark-ollama-pull`.
- Open `http://<server-ip>:8080/`. The first time, it asks you to **set up Trailmark**: paste the setup key from
  `docker logs trailmark` (or your `TRAILMARK_TOKEN`) and create your own admin account. Then invite everyone else
  from **People**; see [Accounts and libraries](accounts.md). Trailmark also shows up on the CasaOS dashboard.

![First-time setup](images/setup.png)

## Settings (`.env`)

| Variable | Default | |
|---|---|---|
| `TRAILMARK_TOKEN` | generated | Server key: the one-time setup key for the first admin, then for scripts. People sign in with their own accounts |
| `TRAILMARK_PUBLIC_URL` | empty | The address people use, e.g. `https://guides.example.com`. Used in share links and Racky "Edit" links |
| `TRAILMARK_PORT` | `8080` | Host port |
| `TRAILMARK_AI` | `ollama` | `ollama`, `claude` or `none` |
| `OLLAMA_MODEL` | `gemma4:e4b` | Any Ollama model tag. Change it, then `docker compose up -d` pulls it |
| `TRAILMARK_AI_VISION` | `true` | Send each step's screenshot to the model (needs a vision model) |
| `TRAILMARK_AI_CONCURRENCY` | `1` | Model calls at once. Everyone's AI polish queues and takes turns step by step |
| `OLLAMA_CONTEXT_LENGTH` | `8192` | Model context. Trailmark sends one step at a time, so 8K is plenty and saves GPU memory |
| `ANTHROPIC_API_KEY`, `CLAUDE_MODEL` | empty, `claude-sonnet-5-5` | Use Claude instead of the local model |
| `TRAILMARK_AUTO_REDACT` | `false` | `true` blurs what **Find private info** would find in every new screenshot, before anyone sees it |
| `TRAILMARK_REDACT_WORDS` | empty | Extra words to always find and blur, comma separated (customer names, code names) |
| `TRAILMARK_TRASH_DAYS` | `30` | Days a deleted guide stays in the trash before it is removed for good |
| `TRAILMARK_WINDOWS_URL` | latest GitHub release | Where **Get the recorder** sends people for the Windows installer. `TrailmarkSetup.exe` or `Trailmark.exe` in `<data>/downloads/` is served instead when it exists |
| `RACKY_*` | empty | See [Racky integration](racky.md) |

Finding private information uses Tesseract OCR, which is part of the Docker image and runs on the CPU. Nothing
from it goes to the AI model.

## The GPU: NVIDIA T1000 (8 GB)

The T1000 is a small, low-power workstation card (Turing, 8 GB). For Trailmark that is fine: the model only rewrites
one short step at a time, so memory matters more than speed.

- **Model:** `gemma4:e4b` (default) is about 6.6 GB with its vision part, so it fits with the 8K context and the q8
  KV cache that `docker-compose.yml` sets. Expect a few seconds per step, so a 20-step guide takes a minute or two.
- **If it runs out of memory or is too slow** (`docker logs trailmark-ollama` shows the model partly on the CPU),
  set `OLLAMA_MODEL=gemma4:e2b`: smaller and faster, with slightly plainer wording. `qwen3:8b` is text only
  (set `TRAILMARK_AI_VISION=false`) and too tight on 8 GB with other apps on the card.
- **Many people at once:** the card runs one request at a time (`OLLAMA_NUM_PARALLEL=1`,
  `TRAILMARK_AI_CONCURRENCY=1`). When two people press **Polish with AI** together, their guides take turns step by
  step, so nobody waits for a whole other guide to finish. The editor shows "sharing the AI with N others".
  Polishing is optional: recording, editing and sharing never wait for the GPU.
- Don't run other GPU apps (Plex transcoding, Frigate) on the same card while people are polishing, or the model
  spills into system RAM and gets much slower.

## Reaching it from outside

Put it behind HTTPS (Nginx Proxy Manager, Caddy, or a Cloudflare Tunnel) and set `TRAILMARK_PUBLIC_URL`. Share
links (`/g/...`) are unguessable but public to whoever has them; everything else needs a signed-in account.

## Updating

```bash
cd trailmark && git pull && docker compose up -d --build
```
Database changes are applied automatically on start.
