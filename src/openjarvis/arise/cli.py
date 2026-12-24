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


@click.group(help="Arise - Tanglish voice assistant")
def cli() -> None:
    pass


@cli.command(help="Wait for 'Arise', then talk.")
@click.option("--model", default=None, help="Model to use for replies.")
def listen(model: str | None) -> None:
    from openjarvis.arise.brain import Brain
    from openjarvis.arise.voice import Voice, heard_wake_word

    try:
        voice, brain = Voice(), Brain(model)
    except Exception as exc:
        raise click.ClickException(str(exc)) from exc
    console.print("[cyan]'Arise' nu sollunga. Niruthha Ctrl+C.[/cyan]")
    try:
        while True:
            if not heard_wake_word(voice.listen(wake=True)):
                continue
            console.print("[bold]Arise:[/bold] Sollunga, enna doubt?")
            voice.say("சொல்லுங்க, என்ன doubt?", console)
            while True:
                text = voice.listen()
                if not text:
                    break
                console.print(f"You: {escape(text)}")
                if not any(word in text.lower() for word in _STOP):
                    if _run_command(text.lower(), voice):
                        continue
                if any(word in text.lower() for word in _STOP):
                    break
                try:
                    show, say = brain.reply(text)
                except Exception as exc:
                    console.print(f"[red]Model error: {escape(str(exc))}[/red]")
                    break
                console.print(f"[bold]Arise:[/bold] {escape(show)}")
                voice.say(say, console)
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


def main() -> None:
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
    cli()
