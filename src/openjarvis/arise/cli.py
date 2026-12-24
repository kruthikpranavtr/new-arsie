"""``arise`` command line."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import click
from rich.console import Console
from rich.markup import escape

console = Console()
_STOP = ("stop arise", "arise stop", "bye arise", "போதும்", "nirutthu")


@click.group(help="Arise - Tanglish voice assistant")
def cli() -> None:
    pass


@cli.command(help="Wait for 'Arise', then talk.")
@click.option("--model", default=None, help="Model to use for replies.")
def listen(model: str | None) -> None:
    from openjarvis.arise.brain import Brain
    from openjarvis.arise.voice import Voice, heard_wake_word

    voice, brain = Voice(), Brain(model)
    console.print("[cyan]'Arise' nu sollunga. Niruthha Ctrl+C.[/cyan]")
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
            if any(word in text.lower() for word in _STOP):
                break
            try:
                show, say = brain.reply(text)
            except Exception as exc:
                console.print(f"[red]Model error: {escape(str(exc))}[/red]")
                break
            console.print(f"[bold]Arise:[/bold] {escape(show)}")
            voice.say(say, console)


@cli.command(help="Watch CPU, RAM, disk and battery.")
@click.option("--every", default=30, show_default=True, help="Seconds between checks.")
@click.option("--quiet", is_flag=True, help="Print alerts without speaking.")
def monitor(every: int, quiet: bool) -> None:
    from openjarvis.arise.monitor import check, read_stats, top_memory_processes

    voice = None
    if not quiet:
        from openjarvis.arise.voice import Voice

        voice = Voice()
    last: dict[str, float] = {}
    console.print("[cyan]System-a paathutu irukken. Niruthha Ctrl+C.[/cyan]")
    while True:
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

    done = relay(
        goal, project.resolve(), plan=brain.complete, approve=approve, rounds=rounds
    )
    console.print(
        f"[green]{done} step mudinjadhu. Report: ~/.openjarvis/arise-reports[/green]"
    )


def main() -> None:
    if sys.platform == "win32":
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", errors="replace")
    cli()
