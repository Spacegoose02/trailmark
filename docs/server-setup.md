# Server setup

Trailmark runs as two containers: the **Trailmark server** (guides, editor, share links) and **Ollama** (the local
AI model on your GPU). Target setup: Debian with CasaOS, in a Proxmox VM or LXC, with an NVIDIA RTX A2000 (8 GB).

## 1. Give Debian the GPU (Proxmox)

**Debian in a VM (PCI passthrough)**
1. Proxmox host BIOS: enable VT-d (Intel) or AMD-Vi / IOMMU (AMD).
2. Host: in `/etc/default/grub` add `intel_iommu=on iommu=pt` (or `amd_iommu=on iommu=pt`) to
   `GRUB_CMDLINE_LINUX_DEFAULT`, run `update-grub`, add `vfio`, `vfio_iommu_type1`, `vfio_pci` to `/etc/modules`, reboot.
3. VM → **Hardware → Add → PCI Device** → the A2000, tick **All Functions** and **PCI-Express** (machine type q35).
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
docker run --rm --gpus all ubuntu nvidia-smi   # must list the A2000
```

## 3. Start Trailmark

```bash
git clone https://github.com/Spacegoose02/trailmark.git && cd trailmark
cp .env.example .env      # edit: TRAILMARK_PUBLIC_URL, model, Racky
docker compose up -d --build
docker logs trailmark     # first start prints the access token
```

- Data: `/DATA/AppData/trailmark/data` (guides, screenshots, `token.txt`) and `/DATA/AppData/trailmark/ollama` (models).
  Back up the first one.
- The first start downloads the model (~7 GB for `gemma4:e4b`), so AI polish works a few minutes later.
  Watch it with `docker logs -f trailmark-ollama-pull`.
- Open `http://<server-ip>:8080/` and sign in with the token. Trailmark also shows up on the CasaOS dashboard.

![Sign-in page](images/sign-in.png)

## Settings (`.env`)

| Variable | Default | |
|---|---|---|
| `TRAILMARK_TOKEN` | generated | Access token for the editor, Windows app and extension |
| `TRAILMARK_PUBLIC_URL` | empty | The address people use, e.g. `https://guides.example.com`. Used in share links and Racky "Edit" links |
| `TRAILMARK_PORT` | `8080` | Host port |
| `TRAILMARK_AI` | `ollama` | `ollama`, `claude` or `none` |
| `OLLAMA_MODEL` | `gemma4:e4b` | Any Ollama model tag. Change it, then `docker compose up -d` pulls it |
| `TRAILMARK_AI_VISION` | `true` | Send each step's screenshot to the model (needs a vision model) |
| `ANTHROPIC_API_KEY`, `CLAUDE_MODEL` | empty, `claude-sonnet-5-5` | Use Claude instead of the local model |
| `RACKY_*` | empty | See [Racky integration](racky.md) |

**Which model on an 8 GB card:** `gemma4:e4b` (default, reads screenshots), `qwen3:8b` (text only, stronger
writing; set `TRAILMARK_AI_VISION=false`), or `gemma4:e2b` (smaller, faster).

## Reaching it from outside

Put it behind HTTPS (Nginx Proxy Manager, Caddy, or a Cloudflare Tunnel) and set `TRAILMARK_PUBLIC_URL`. Share
links (`/g/...`) are unguessable but public to whoever has them; everything else needs the token.

## Updating

```bash
cd trailmark && git pull && docker compose up -d --build
```
Database changes are applied automatically on start.
