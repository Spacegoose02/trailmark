"""A stand-in for Ollama so the docs screenshots can be taken without a GPU.

It answers /api/chat instantly. Polish returns the draft step with a little tidying, titles come from a fixed list,
and translation uses the small Spanish phrase list below. None of this is real model output: the screenshots only
show the editor around it.
"""
import json
import re
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SLOW = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0  # seconds per answer, to catch the progress bar

SPANISH = {
    "Reset a user's VPN token": "Restablecer el token VPN de un usuario",
    "Assign a VPN ticket and save it": "Asignar un ticket de VPN y guardarlo",
    "How to take a VPN ticket, set its priority and save it.": "Cómo tomar un ticket de VPN, fijar su prioridad y guardarlo.",
    "Go to": "Ve a", "Select": "Selecciona", "from": "en", "Click": "Haz clic en", "Press": "Pulsa",
    "Type": "Escribe", "into": "en", "Check": "Marca", "Drag": "Arrastra", "onto": "a",
    "Scroll down to": "Desplázate hacia abajo hasta", "Right-click": "Haz clic derecho en",
    "Switch to the": "Cambia a la pestaña", "tab": "", "Reload the page": "Recarga la página",
}


def spanish(text: str) -> str:
    if text in SPANISH:
        return SPANISH[text]
    parts = re.split(r"(\*\*[^*]+\*\*|`[^`]+`)", text)
    out = []
    for p in parts:
        if p.startswith("**") or p.startswith("`"):
            out.append(p)
            continue
        for en in sorted((k for k in SPANISH if " " not in k or k.startswith(("Scroll", "Switch", "Go to", "Reload"))),
                         key=len, reverse=True):
            p = re.sub(rf"(?<!\w){re.escape(en)}(?!\w)", SPANISH[en], p)
        out.append(p)
    return re.sub(r"\s+", " ", "".join(out)).strip()


def answer(system: str, user: str) -> dict:
    if "translate the title" in system:
        d = json.loads(user)
        return {"title": spanish(d["title"]), "summary": spanish(d.get("summary", ""))}
    if "You translate steps" in system:
        d = json.loads(user)
        return {"text": spanish(d["text"]), "tip": spanish(d.get("tip", "")), "labels": [spanish(x) for x in d["labels"]]}
    if "title and summarise" in system:
        return {"title": "Request time off in Harbor HR",
                "summary": "How to book vacation or other leave so your manager can approve it."}
    draft = user.rsplit("DRAFT:", 1)[-1].strip()
    return {"text": draft, "tip": ""}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        self._send({"models": [{"name": "gemma4:e4b"}]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        msgs = body.get("messages", [])
        system = next((m["content"] for m in msgs if m["role"] == "system"), "")
        user = next((m["content"] for m in msgs if m["role"] == "user"), "")
        time.sleep(SLOW)
        self._send({"message": {"role": "assistant", "content": json.dumps(answer(system, user), ensure_ascii=False)}})

    def _send(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 11435), H).serve_forever()
