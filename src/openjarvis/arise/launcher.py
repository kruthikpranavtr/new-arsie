"""Desktop icon: open the Arise website in its own app window, with no console.

Run with ``pythonw -m openjarvis.arise.launcher``. It shows a loading screen at
once, starts ``arise web`` in the background if nothing answers on the port, and
the loading screen switches to Arise as soon as it is up. Only the standard
library is imported, so the window appears quickly.
"""

from __future__ import annotations

import socket
import subprocess
import sys
import tempfile
from pathlib import Path

PORT = 8765
URL = f"http://127.0.0.1:{PORT}/"
CHROME = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
]
APP_PROFILE = Path.home() / ".openjarvis" / "arise" / "app-window"

LOADING = """<!DOCTYPE html><html><head><meta charset="utf-8"><title>Arise</title>
<style>html,body{height:100%;margin:0;background:#0f0f10;color:#ececec;
font:16px "Segoe UI",system-ui,sans-serif;display:grid;place-items:center}
.c{text-align:center}img{width:140px;height:140px;filter:drop-shadow(0 0 24px rgba(240,136,62,.5));
animation:b 1.6s ease-in-out infinite}@keyframes b{50%{transform:scale(1.06)}}
p{color:#9a9aa2}</style></head><body><div class="c">
<img src="LOGO" alt=""><h2>Arise start aagudhu…</h2><p>Konjam wait pannunga.</p></div>
<script>
const url = "URL";
function tryOpen() {
  fetch(url + "api/info", {mode: "no-cors"}).then(() => location.replace(url))
    .catch(() => setTimeout(tryOpen, 700));
}
tryOpen();
</script></body></html>"""


def port_open(port: int = PORT) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.5):
            return True
    except OSError:
        return False


def start_server() -> None:
    # pythonw has no console, so no terminal window opens for the server.
    scripts = Path(sys.executable).parent
    python = scripts / "pythonw.exe"
    if not python.exists():
        python = Path(sys.executable)
    log = Path.home() / ".openjarvis" / "arise" / "web.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("ab") as out:
        subprocess.Popen(
            [str(python), "-m", "openjarvis.cli", "web", "--no-browser"],
            cwd=Path.home(), stdin=subprocess.DEVNULL, stdout=out, stderr=out,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
            | getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0),
        )


def loading_page() -> Path:
    logo = Path(__file__).with_name("arise.png").resolve().as_uri()
    page = Path(tempfile.gettempdir()) / "arise-loading.html"
    page.write_text(LOADING.replace("LOGO", logo).replace("URL", URL), encoding="utf-8")
    return page


def main() -> None:
    target = URL
    if not port_open():
        start_server()
        target = loading_page().as_uri()
    chrome = next((c for c in CHROME if c.exists()), None)
    if chrome is None:
        import webbrowser

        webbrowser.open(URL)
        return
    # Its own small profile, so the window opens as an app even when Chrome is open.
    subprocess.Popen([
        str(chrome), f"--app={target}", f"--user-data-dir={APP_PROFILE}",
        "--no-first-run", "--no-default-browser-check", "--start-maximized",
        "--allow-file-access-from-files",
    ])


if __name__ == "__main__":
    main()
