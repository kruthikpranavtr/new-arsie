"""Watch CPU, memory, disk and battery and report problems."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import psutil


@dataclass(frozen=True)
class Alert:
    key: str
    show: str
    say: str


def read_stats() -> dict[str, float | bool | None]:
    battery = psutil.sensors_battery()
    return {
        "cpu": psutil.cpu_percent(interval=1),
        "ram": psutil.virtual_memory().percent,
        "disk": psutil.disk_usage(Path.home().anchor or "/").percent,
        "battery": battery.percent if battery else None,
        "plugged": battery.power_plugged if battery else None,
    }


def check(stats: dict) -> list[Alert]:
    alerts = []
    if stats["cpu"] >= 90:
        alerts.append(
            Alert(
                "cpu",
                f"CPU {stats['cpu']:.0f}% - romba load-la irukku.",
                "CPU ரொம்ப load-ல இருக்கு.",
            )
        )
    if stats["ram"] >= 90:
        alerts.append(
            Alert(
                "ram",
                f"RAM {stats['ram']:.0f}% full aagiduchu.",
                "RAM கிட்டத்தட்ட full ஆகிடுச்சு.",
            )
        )
    if stats["disk"] >= 90:
        alerts.append(
            Alert(
                "disk",
                f"Disk {stats['disk']:.0f}% full. Space clear pannunga.",
                "Disk full ஆகப்போகுது. Space clear பண்ணுங்க.",
            )
        )
    if stats["battery"] is not None and stats["battery"] <= 20 and not stats["plugged"]:
        alerts.append(
            Alert(
                "battery",
                f"Battery {stats['battery']:.0f}%. Charger podunga.",
                "Battery கம்மியா இருக்கு. Charger போடுங்க.",
            )
        )
    if stats["battery"] is not None and stats["battery"] >= 80 and stats["plugged"]:
        text = f"Battery {stats['battery']:.0f}%. Charger eduthudunga."
        alerts.append(
            Alert("charged", text, "Battery charge ஆகிடுச்சு. Charger எடுத்துடுங்க.")
        )
    return alerts


def top_memory_processes(limit: int = 3) -> list[tuple[int, str, float]]:
    found = []
    for proc in psutil.process_iter(["pid", "name", "memory_percent"]):
        info = proc.info
        found.append((info["pid"], info["name"] or "?", info["memory_percent"] or 0.0))
    return sorted(found, key=lambda item: item[2], reverse=True)[:limit]
