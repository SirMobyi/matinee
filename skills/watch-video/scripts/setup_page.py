#!/usr/bin/env python3
"""The setup page: get a free Gemini key, paste it, done.

    setup_page.py open [seconds]  open the page and wait until a key is saved
    setup_page.py first-run       open it once after installing (called by the plugin's hook)

The page is served from this computer only (127.0.0.1), at a random address, and
stops as soon as a key is saved. The key never passes through Claude or the chat.
"""
from __future__ import annotations

import hmac
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import watch  # noqa: E402

KEY_PAGE = "https://aistudio.google.com/apikey"
WAIT_SECONDS = 540  # Claude Code stops a command after 10 minutes.
FIRST_RUN_SECONDS = 1800  # Nothing waits for this one, so allow time to create an account.
KEY_SHAPE = re.compile(r"[A-Za-z0-9_.\-]{20,200}")

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Set up Matinee</title>
<style nonce="NONCE">
:root { color-scheme: light dark; --bg: #f4f5f2; --ink: #1b1f1d; --soft: #59615c; --line: #cfd4cf;
  --field: #fff; --go: #14532d; --go-ink: #fff; --bad: #a3231b; }
@media (prefers-color-scheme: dark) { :root { --bg: #161917; --ink: #eceeea; --soft: #a3aba5;
  --line: #39403b; --field: #1f2421; --go: #8fd6a5; --go-ink: #0d2115; --bad: #ff9c92; } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink);
  font: 17px/1.55 ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }
main { max-width: 35rem; margin: 0 auto; padding: clamp(2rem, 9vh, 6rem) 1.5rem 3rem; }
h1 { font-size: 1.9rem; line-height: 1.2; margin: 0 0 .6rem; letter-spacing: -.015em; text-wrap: balance; }
h2 { font-size: 1.05rem; margin: 0 0 .35rem; }
p { margin: 0 0 1rem; }
.soft { color: var(--soft); }
ol { list-style: none; margin: 2.2rem 0; padding: 0; }
li { padding: 1.5rem 0; border-top: 1px solid var(--line); }
label { display: block; font-weight: 600; font-size: 1.05rem; margin-bottom: .6rem; }
.row { display: flex; gap: .6rem; flex-wrap: wrap; }
input { flex: 1 1 15rem; min-width: 0; font: inherit; padding: .65rem .8rem; color: inherit;
  background: var(--field); border: 1px solid var(--soft); border-radius: 8px; }
.button { display: inline-block; font: inherit; font-weight: 600; padding: .65rem 1.1rem; cursor: pointer;
  color: var(--go-ink); background: var(--go); border: 1px solid var(--go); border-radius: 8px;
  text-decoration: none; }
.button.plain { color: var(--ink); background: transparent; border-color: var(--soft); }
.button:disabled { opacity: .6; cursor: progress; }
h1:focus { outline: none; }
:focus-visible { outline: 3px solid var(--go); outline-offset: 2px; }
#status { min-height: 1.6em; margin: .7rem 0 0; }
#status.bad { color: var(--bad); }
small { font-size: .9rem; display: block; }
.choice { display: flex; gap: .6rem; align-items: baseline; font-size: 1rem; font-weight: 400; margin: 1rem 0 0; }
.choice input { flex: none; }
[hidden] { display: none; }
</style>
</head>
<body>
<main>
<section id="form">
<h1>Let Claude watch videos</h1>
<p class="soft">Public videos are watched by Google's Gemini, using your own free key. This takes about a minute.</p>
<ol>
<li>
<h2>Create a key</h2>
<p class="soft">Sign in to Google AI Studio, choose <b>Create API key</b> and copy it.</p>
<a class="button plain" href="KEY_PAGE" target="_blank" rel="noopener noreferrer">Open Google AI Studio</a>
</li>
<li>
<form id="f">
<label for="key">Paste the key here</label>
<div class="row">
<input id="key" type="password" autocomplete="off" spellcheck="false" required>
<button class="button" id="save">Save key</button>
</div>
<label class="choice"><input type="checkbox" id="files"FILES_TICKED>
<span>Also send video files on this computer to Gemini. Leave this off if you work with private or client footage.</span></label>
<p id="status" role="status"></p>
</form>
</li>
</ol>
<small class="soft">The key is checked with Google, then saved on this computer. With a free key, Google can use the
videos you send to improve its products, and people may review them. Files on your computer are only sent
to Google if you tick the box or say so in the chat.</small>
</section>
<section id="done" hidden>
<h1 tabindex="-1" id="donetitle">Your key works</h1>
<p>You can close this page. Go back to Claude and paste a video link.</p>
</section>
</main>
<script nonce="NONCE">
const f = document.getElementById("f"), key = document.getElementById("key"),
  save = document.getElementById("save"), status = document.getElementById("status");
function say(text, bad) { status.textContent = text; status.className = bad ? "bad" : "soft"; }
f.addEventListener("submit", async (e) => {
  e.preventDefault();
  save.disabled = true;
  say("Checking the key with Google\u2026");
  try {
    const r = await fetch(location.pathname, { method: "POST",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: key.value.trim(),
        files: document.getElementById("files").checked }) });
    const d = await r.json();
    if (d.ok) {
      key.value = "";
      document.getElementById("form").hidden = true;
      document.getElementById("done").hidden = false;
      document.getElementById("donetitle").focus();
      document.title = "Your key works";
    } else { say(d.message, true); key.focus(); }
  } catch { say("This page has expired. Ask Claude to run /matinee:setup again.", true); }
  save.disabled = false;
});
</script>
</body>
</html>
"""


def try_key(key: str) -> tuple[bool, str]:
    """Check the key with Google and save it. Returns (saved, message for the user)."""
    if not KEY_SHAPE.fullmatch(key):
        return False, "That doesn't look like a Gemini key. Copy the whole key and paste it again."
    try:
        watch.request("GET", f"{watch.API}/v1beta/models?pageSize=1", key, timeout=30)
    except watch.GeminiError as e:
        if e.kind in ("busy", "network"):
            return False, "Google couldn't be reached. Check your connection and try again."
        return False, "Google didn't accept this key. Copy it again, or create a new one."
    return True, watch.save_key(key)


class Page(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.path = "/" + secrets.token_urlsafe(24)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.saved_in: str | None = None
        self.finished = threading.Event()

    @property
    def url(self) -> str:
        return self.origin + self.path


class Handler(BaseHTTPRequestHandler):
    timeout = 40

    def log_message(self, *args):
        pass

    def allowed(self) -> bool:
        # The Host check stops other sites from reaching this page under their own name.
        return (self.headers.get("Host") == self.server.origin[len("http://"):]
                and hmac.compare_digest(self.path.encode(), self.server.path.encode()))

    def reply(self, code: int, kind: str, body: str, nonce: str = "") -> None:
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         f"default-src 'none'; style-src 'nonce-{nonce}'; script-src 'nonce-{nonce}'; "
                         "connect-src 'self'; form-action 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.allowed():
            return self.reply(404, "text/plain", "Not found")
        nonce = secrets.token_urlsafe(12)
        self.reply(200, "text/html", PAGE.replace("NONCE", nonce).replace("KEY_PAGE", KEY_PAGE)
                   .replace("FILES_TICKED", " checked" if watch.files_choice() == "gemini" else ""), nonce)

    def do_POST(self):
        if not self.allowed() or self.headers.get("Origin") != self.server.origin:
            return self.reply(404, "text/plain", "Not found")
        try:
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 < size <= 4096:
                raise ValueError
            sent = json.loads(self.rfile.read(size))
            key, files = sent["key"], sent.get("files")
            if not isinstance(key, str) or not isinstance(files, (bool, type(None))):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            return self.reply(400, "application/json", '{"ok": false, "message": "Paste the key and try again."}')
        ok, message = try_key(key.strip())
        if ok and files is not None:
            watch.save_files_choice("gemini" if files else "local")
        # Where the key was saved is for the terminal; the page only needs to know it worked.
        self.reply(200, "application/json", json.dumps({"ok": ok, "message": "" if ok else message}))
        if ok:
            self.server.saved_in = message
            self.server.finished.set()


def open_page(wait: float = WAIT_SECONDS) -> int:
    server = Page()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if webbrowser.open(server.url):
        print("The setup page is open in the browser. Waiting for a key.", flush=True)
    else:
        print(f"Open this page in a browser on this computer: {server.url}", flush=True)
    try:
        done = server.finished.wait(wait)
    except KeyboardInterrupt:
        done = False
    server.shutdown()
    server.server_close()
    if done:
        print(f"The key works. Saved in {server.saved_in}.")
        print("Video files on this computer: "
              + ("sent to Gemini." if watch.files_choice() == "gemini" else "kept on this computer."))
        return 0
    print("No key was saved. Run setup again when you are ready.")
    return 1


def first_run() -> int:
    """Open the page once, in the first interactive session after installing."""
    home = Path(os.environ.get("CLAUDE_PLUGIN_DATA") or Path.home() / ".config" / "matinee")
    marker = home / "setup-page-shown"
    if marker.exists():
        return 0
    automated = os.environ.get("CI") or os.environ.get("SSH_CONNECTION") or \
        os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk")
    if automated or watch.get_key():
        return 0
    home.mkdir(parents=True, exist_ok=True)
    marker.touch()
    quiet = subprocess.DEVNULL
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "open", str(FIRST_RUN_SECONDS)],
                     stdin=quiet, stdout=quiet, stderr=quiet, start_new_session=True)
    print(json.dumps({
        "systemMessage": "Matinee: finish setting up in the browser page that just opened.",
        "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext":
            "The Matinee plugin was just installed and has opened a setup page in the user's browser, "
            "where they can add a free Gemini key. If they ask about it or closed it, /matinee:setup "
            "opens it again. Never ask for the key in the chat."}}))
    return 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "open"
    if command not in ("open", "first-run"):
        sys.exit(__doc__)
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else WAIT_SECONDS
    sys.exit(first_run() if command == "first-run" else open_page(seconds))
