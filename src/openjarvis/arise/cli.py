"""``arise`` command line."""

from __future__ import annotations

import sys
import time
import webbrowser
from pathlib import Path

import click
from rich.console import Console
from rich.markup import escape

console = Console()
_REPLY_WORDS = ("reply", "anuppu", "send", "அனுப்பு", "ரிப்ளை")
_MAIL_NOW = []  # set by 'arise run' to ask Chrome for a Gmail check
_DAEMON = []  # the running 'arise run' daemon, for away mode
_AWAY_ON = ("away mode", "veliya poren", "வெளிய போறேன்", "வெளியே போறேன்", "auto mode")
_AWAY_OFF = ("away stop", "away mode stop", "vandhutten", "வந்துட்டேன்", "away off")
_STOP = ("stop arise", "arise stop", "bye arise", "போதும்", "nirutthu")


def _reply_whatsapp(voice) -> None:
    """Ask who and what, then open a draft for the user to send."""
    from openjarvis.arise.whatsapp import draft_link, number_for

    console.print("[bold]Arise:[/bold] Yaarukku?")
    voice.say("யாருக்கு?", console)
    name = voice.listen()
    console.print("[bold]Arise:[/bold] Enna anuppanum?")
    voice.say("என்ன அனுப்பணும்?", console)
    message = voice.listen()
    if not message:
        console.print("[bold]Arise:[/bold] Message kekkala. Cancel pannitten.")
        return
    console.print(f"To {escape(name or '?')}: {escape(message)}")
    webbrowser.open(draft_link(message, number_for(name)))
    console.print("[bold]Arise:[/bold] Paathutu neenga Send press pannunga.")
    voice.say("பாத்துட்டு நீங்க send press பண்ணுங்க.", console)


def _run_command(text: str, voice) -> bool:
    """Handle mail and WhatsApp requests without asking the model."""
    if _DAEMON:
        from openjarvis.arise.daemon import on_off

        # Right after "Arise", a short "turn off" (any script) is enough.
        if on_off(text, need_name=False) == "off":
            _DAEMON[0].turn_off()
            raise _StopConversation
    if _DAEMON and any(word in text for word in _AWAY_OFF):
        _DAEMON[0].stop_away("Welcome back! Away mode off.")
        return True
    if _DAEMON and any(word in text for word in _AWAY_ON):
        console.print("[bold]Arise:[/bold] Claude enna pannanum? Goal sollunga.")
        voice.say("Claude என்ன பண்ணணும்? Goal சொல்லுங்க.", console)
        goal = voice.listen()
        if not goal:
            console.print("[bold]Arise:[/bold] Goal kekkala. Cancel.")
            return True
        console.print(f"[bold]Arise:[/bold] Goal: {escape(goal)}. Away mode start.")
        voice.say("சரி, away mode start பண்றேன். நீங்க போயிட்டு வாங்க.", console)
        _DAEMON[0].start_away(goal)
        return True
    whatsapp = "whatsapp" in text or "வாட்ஸ்" in text
    if whatsapp and any(word in text for word in _REPLY_WORDS):
        _reply_whatsapp(voice)
        return True
    if whatsapp:
        webbrowser.open("https://web.whatsapp.com")
        console.print("[bold]Arise:[/bold] WhatsApp open panren.")
        voice.say("WhatsApp open பண்றேன்.", console)
        return True
    if "mail" in text or "மெயில்" in text:
        if _MAIL_NOW and _MAIL_NOW[0]():
            console.print("[bold]Arise:[/bold] Gmail check panren, konjam nerathula solren.")
            voice.say("Gmail check பண்றேன்.", console)
        else:
            _announce_mail(voice)
        return True
    return False


def _announce_mail(voice, seen: set[str] | None = None) -> None:
    """Show unread mail; with *seen*, only messages not announced before."""
    from openjarvis.arise import mail

    if not mail.configured():
        if seen is None:
            console.print("Mail setup illa. ARISE.md paarunga.")
        return
    try:
        messages = mail.unread()
    except Exception as exc:
        problem = f"error:{exc}"
        if seen is None or problem not in seen:
            console.print(f"[red]Mail check mudiyala: {escape(str(exc))}[/red]")
        if seen is not None:
            seen.add(problem)
        return
    if seen is not None:
        messages = [item for item in messages if item[0] not in seen]
        seen.update(item[0] for item in messages)
    elif not messages:
        console.print("[bold]Arise:[/bold] Pudhu mail edhuvum illa.")
    for _, sender, subject in messages:
        line = f"{sender}: {subject}"
        console.print(f"[bold]Mail[/bold] {escape(line)}")
    if voice and messages:
        # Sender and subject stay on screen; the online voice gets only a count.
        voice.say(f"{len(messages)} புது mail வந்திருக்கு.", console)


class _StopConversation(Exception):
    pass


def _converse(voice, brain, show_heard: bool = False) -> None:
    try:
        _converse_loop(voice, brain, show_heard)
    except _StopConversation:
        pass


def _converse_loop(voice, brain, show_heard: bool = False) -> None:
    """After the wake word: answer questions until silence or 'stop'."""
    console.print("[bold]Arise:[/bold] Sollunga, enna doubt?")
    voice.say("சொல்லுங்க, என்ன doubt?", console)
    while True:
        text = voice.listen()
        if not text:
            if show_heard:
                console.print(f"[dim]kelvi kekkala: {voice.last_miss}[/dim]")
            return
        console.print(f"You: {escape(text)}")
        if any(word in text.lower() for word in _STOP):
            return
        if _run_command(text.lower(), voice):
            continue
        try:
            show, say = brain.reply(text)
        except Exception as exc:
            console.print(f"[red]Model error: {escape(str(exc))}[/red]")
            return
        console.print(f"[bold]Arise:[/bold] {escape(show)}")
        voice.say(say, console)


@click.group(help="Arise - Tanglish voice assistant")
def cli() -> None:
    pass


@cli.command(help="Wait for 'Arise', then talk.")
@click.option("--model", default=None, help="Model to use for replies.")
@click.option("--show-heard", is_flag=True, help="Print what the mic heard.")
def listen(model: str | None, show_heard: bool) -> None:
    from openjarvis.arise.brain import Brain
    from openjarvis.arise.voice import Voice, heard_wake_word

    try:
        voice, brain = Voice(), Brain(model)
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc
    console.print("[cyan]'Arise' nu sollunga. Niruthha Ctrl+C.[/cyan]")
    if show_heard:
        console.print(f"[dim]Mic threshold: {voice.threshold:.0f}[/dim]")
    try:
        while True:
            heard = voice.listen(wake=True)
            if show_heard and heard:
                console.print(f"[dim]kettadhu: {escape(heard)}[/dim]")
            if not heard_wake_word(heard):
                continue
            _converse(voice, brain, show_heard)
    except Exception as exc:
        raise click.ClickException(f"Mic / voice error: {exc}") from exc


@cli.command(help="Watch CPU, RAM, disk, battery, internet and mail.")
@click.option("--every", default=30, show_default=True, help="Seconds between checks.")
@click.option("--quiet", is_flag=True, help="Print alerts without speaking.")
def monitor(every: int, quiet: bool) -> None:
    from openjarvis.arise.monitor import check, read_stats, top_memory_processes
    from openjarvis.arise.resilience import online

    voice = None
    if not quiet:
        from openjarvis.arise.voice import Voice

        try:
            voice = Voice()
        except Exception as exc:
            console.print(
                f"[yellow]Voice illa, text mattum: {escape(str(exc))}[/yellow]"
            )
    last: dict[str, float] = {}
    console.print("[cyan]System-a paathutu irukken. Niruthha Ctrl+C.[/cyan]")
    seen: set[str] = set()
    connected = True
    while True:
        now = online()
        if now != connected:
            connected = now
            console.print("Internet vandhuduchu." if now else "Internet poiduchu.")
        if now:
            _announce_mail(voice, seen)
        for alert in check(read_stats()):
            if time.monotonic() - last.get(alert.key, -1e9) < 600:
                continue
            last[alert.key] = time.monotonic()
            console.print(f"[yellow]Arise: {alert.show}[/yellow]")
            if alert.key == "ram":
                for pid, name, share in top_memory_processes():
                    console.print(f"  {escape(name)} (pid {pid}): {share:.0f}%")
            if voice:
                voice.say(alert.say, console)
        time.sleep(every)


@cli.command(help="Plan, run in Claude Code, read the report, repeat.")
@click.argument("goal")
@click.option(
    "--project",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
    default=".",
    show_default=True,
)
@click.option("--rounds", default=5, show_default=True, type=click.IntRange(1, 30))
@click.option("--model", default=None, help="Planner model.")
@click.option("--yes", is_flag=True, help="Do not ask before each step.")
def auto(goal: str, project: Path, rounds: int, model: str | None, yes: bool) -> None:
    from openjarvis.arise.brain import Brain
    from openjarvis.arise.relay import relay

    brain = Brain(model)

    def approve(prompt: str) -> bool:
        console.print(f"\n[bold]Adutha prompt:[/bold]\n{escape(prompt)}\n")
        return yes or click.confirm("Claude Code-ku anuppava?", default=False)

    try:
        done = relay(
            goal,
            project.resolve(),
            plan=brain.complete,
            approve=approve,
            rounds=rounds,
            notify=console.print,
        )
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc
    console.print(
        f"[green]{done} step mudinjadhu. Report: ~/.openjarvis/arise-reports[/green]"
    )


@cli.command(help="Open Arise as a webpage on this laptop.")
@click.option("--port", default=8765, show_default=True, help="Local port.")
@click.option("--model", default=None, help="Model to use for replies.")
@click.option("--no-browser", is_flag=True, help="Do not open the browser.")
def web(port: int, model: str | None, no_browser: bool) -> None:
    from openjarvis.arise.web import serve

    try:
        server = serve(port, model)
    except OSError as exc:
        raise click.ClickException(f"Port {port} busy: {exc}") from exc
    url = f"http://127.0.0.1:{port}"
    console.print(f"[cyan]Arise webpage: {url}  (niruthha Ctrl+C)[/cyan]")
    if not no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


_PORT = 8765


def _port_open(port: int = _PORT) -> bool:
    import socket

    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1):
            return True
    except OSError:
        return False


@cli.command("run", help="Run Arise all the time: voice, monitor, mail, Claude, WhatsApp.")
@click.option("--model", default=None, help="Model to use for replies.")
@click.option("--no-whatsapp", is_flag=True, help="Do not open WhatsApp Web.")
@click.option("--no-gmail", is_flag=True, help="Do not read Gmail in Chrome.")
@click.option("--port", default=_PORT, show_default=True, help="Webpage port.")
@click.option("--show-heard", is_flag=True, help="Log what the mic heard.")
def run_all(model: str | None, no_whatsapp: bool, no_gmail: bool, port: int,
            show_heard: bool) -> None:
    import threading

    from openjarvis.arise.brain import Brain
    from openjarvis.arise.daemon import Daemon, Log
    from openjarvis.arise.voice import Voice
    from openjarvis.arise.web import serve

    log = Log(lambda line: console.print(escape(line)))
    try:
        voice, brain = Voice(), Brain(model)
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc
    if _port_open(port):
        log(f"Port {port} already in use; webpage skipped.")
    else:
        server = serve(port, model, log)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        log(f"Webpage: http://127.0.0.1:{port}")
    daemon = Daemon(voice, brain, log, whatsapp=not no_whatsapp, gmail=not no_gmail)
    daemon.start_background()
    _MAIL_NOW[:] = [daemon.check_mail_now]
    _DAEMON[:] = [daemon]
    daemon.show_heard = show_heard
    log(f"Mic threshold: {voice.threshold:.0f}")
    daemon.say("Vanakkam! Arise ready. 'Arise' nu koopidunga.",
               "வணக்கம்! Arise ready.")
    try:
        daemon.run(lambda: _converse(voice, brain, show_heard))
    except KeyboardInterrupt:
        pass


@cli.command("app", help="Open the Arise desktop window (starts the website if needed).")
def app() -> None:
    import subprocess
    import time

    if not _port_open():
        exe = Path(sys.executable).with_name("arise.exe")
        # Only the website; 'arise run' (voice, WhatsApp, Claude) is started on purpose.
        command = [str(exe), "web", "--no-browser"] if exe.exists() \
            else [sys.executable, "-m", "openjarvis.cli", "web", "--no-browser"]
        info = subprocess.STARTUPINFO()
        info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        info.wShowWindow = 7  # minimized, not focused
        subprocess.Popen(
            command, cwd=Path.home(), startupinfo=info,
            creationflags=subprocess.CREATE_NEW_CONSOLE,
        )
        for _ in range(180):
            if _port_open():
                break
            time.sleep(1)
    url = f"http://127.0.0.1:{_PORT}"
    chrome = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    if chrome.exists():
        subprocess.Popen([str(chrome), f"--app={url}"])
    else:
        webbrowser.open(url)


@cli.command("mail-add", help="Save a mail account (asks for its app password).")
@click.argument("address")
@click.option("--host", default="", help="IMAP server (default from the address).")
def mail_add(address: str, host: str) -> None:
    from openjarvis.arise import mail

    password = click.prompt(f"{address} app password", hide_input=True)
    try:
        mail.save_account(address, password.replace(" ", ""), host)
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc
    console.print(f"[green]{escape(address)} save aachu (Windows Credential Manager).[/green]")
    try:
        account = next(a for a in mail.accounts() if a["email"] == address)
        found = mail.fetch(account, days=1, limit=3)
        console.print(f"[green]Login OK. Inniku {len(found)} mail paathen.[/green]")
    except Exception as exc:
        console.print(f"[red]Login check mudiyala: {escape(str(exc))}[/red]")


@cli.command("mail-check", help="Show important mail from the last few days.")
@click.option("--days", default=2, show_default=True)
@click.option("--all", "show_all", is_flag=True, help="Also mail shown before.")
def mail_check(days: int, show_all: bool) -> None:
    from openjarvis.arise import mail

    if not mail.configured():
        raise click.ClickException("Mail account illa. 'arise mail-add you@gmail.com'.")
    if show_all:
        for account in mail.accounts():
            try:
                for m in mail.fetch(account, days=days):
                    tag = mail.LABELS.get(m.category, "-")
                    console.print(f"[{escape(tag)}] {escape(m.sender)}: {escape(m.subject)}")
            except Exception as exc:
                console.print(f"[red]{escape(account['email'])}: {escape(str(exc))}[/red]")
        return
    items, errors = mail.important_new(days=days)
    for error in errors:
        console.print(f"[red]{escape(error)}[/red]")
    show, _ = mail.summary(items)
    console.print(escape(show) if items else "Important mail pudhusa illa.")


@cli.command("claude-hook", help="Tell Arise when a Claude Code task finishes.")
@click.option("--remove", is_flag=True, help="Remove the hook instead.")
def claude_hook(remove: bool) -> None:
    from openjarvis.arise.claude_bridge import CLAUDE_SETTINGS, install_hook, remove_hook

    if remove:
        changed = remove_hook()
        console.print("Hook remove aachu." if changed else "Hook illa.")
        return
    changed = install_hook()
    console.print(
        f"[green]Hook add aachu: {CLAUDE_SETTINGS}[/green]" if changed else "Hook munnadiye irukku."
    )


@cli.command(help="Away mode: Claude works on GOAL, ChatGPT gives each next prompt.")
@click.argument("goal", required=False)
@click.option("--rounds", default=10, show_default=True, type=click.IntRange(1, 50))
@click.option("--stop", is_flag=True, help="Stop away mode.")
def away(goal: str | None, rounds: int, stop: bool) -> None:
    import json

    from openjarvis.arise.claude_hook import EVENTS

    if not stop and not goal:
        raise click.UsageError("Goal kudunga, illa --stop.")
    event = {"kind": "away_stop"} if stop else {"kind": "away_start", "goal": goal, "rounds": rounds}
    EVENTS.parent.mkdir(parents=True, exist_ok=True)
    with EVENTS.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event, ensure_ascii=False) + "\n")
    if not _port_open():
        console.print("[yellow]'arise run' odala; adhu start aanadhum idhu nadakkaadhu.[/yellow]")
    else:
        console.print("[green]Arise-ku sollitten.[/green]")


@cli.command(help="Add Arise to the Desktop and to Windows startup.")
@click.option("--no-startup", is_flag=True, help="Only the Desktop icon.")
def install(no_startup: bool) -> None:
    import subprocess

    exe = Path(sys.executable).with_name("arise.exe")
    if not exe.exists():
        raise click.ClickException(f"{exe} illa. 'uv sync' odunga.")
    repo = Path(__file__).resolve().parents[3]
    icon = repo / "assets" / "arise.ico"
    icon_path = str(icon) if icon.exists() else r"C:\Windows\System32\SHELL32.dll,137"
    script = r"""
$s = New-Object -ComObject WScript.Shell
function Add-Link($path, $target, $args, $style) {
  $l = $s.CreateShortcut($path); $l.TargetPath = $target; $l.Arguments = $args
  $l.WorkingDirectory = $env:USERPROFILE; $l.IconLocation = $env:ARISE_ICON
  $l.WindowStyle = $style; $l.Description = 'Arise voice assistant'; $l.Save()
}
$desk = [Environment]::GetFolderPath('Desktop')
Add-Link (Join-Path $desk 'Arise.lnk') $env:ARISE_EXE 'app' 7
if ($env:ARISE_STARTUP -eq '1') {
  $up = [Environment]::GetFolderPath('Startup')
  Add-Link (Join-Path $up 'Arise.lnk') $env:ARISE_EXE 'run' 7
}
"""
    import os

    env = dict(os.environ, ARISE_EXE=str(exe), ARISE_ICON=icon_path,
               ARISE_STARTUP="0" if no_startup else "1")
    done = subprocess.run(["powershell", "-NoProfile", "-Command", script], env=env,
                          capture_output=True, text=True)
    if done.returncode != 0:
        raise click.ClickException(done.stderr.strip())
    console.print("[green]Desktop-la 'Arise' icon vandhuduchu.[/green]")
    if not no_startup:
        console.print("[green]Laptop on pannina Arise thaane start aagum.[/green]")
    if not icon.exists():
        console.print(f"Icon maatha: {icon} file-a podunga, aprom 'arise install' thirumba odunga.")


def main() -> None:
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
    cli()
