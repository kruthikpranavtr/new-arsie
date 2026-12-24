# Arise

Tanglish voice assistant built on [OpenJarvis](https://github.com/open-jarvis/OpenJarvis)
(Apache 2.0).

## Setup (Windows, PowerShell)

1. Install [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com/).
2. In this folder:

       uv sync --extra speech
       uv pip install edge-tts
       ollama pull qwen3:8b

If you use another local engine, set `ARISE_ENGINE` (default `ollama`).

## Run

       uv run --no-sync arise listen
       uv run --no-sync arise monitor
       uv run --no-sync arise auto "add a login page" --project C:\path\to\project

`arise auto` needs Claude Code installed and signed in. It asks before each step
unless you pass `--yes`.

## Privacy

- Only a local model (Ollama) is used. `ARISE_ALLOW_CLOUD=1` allows cloud ones.
- `ARISE_VOICE=off` stops reply text going to the online voice.
- Usage analytics is off unless you type Y during `jarvis init`.
- This repository is public. Never commit passwords, keys or phone numbers.
  Contacts go in `~/.openjarvis/arise/contacts.json`, for example
  `{"Kumar": "91XXXXXXXXXX"}`.
- Do not run `jarvis self-update`; it installs upstream OpenJarvis.

## Good to know

- The Tamil voice uses `edge-tts`, which sends the reply text to Microsoft's
  online service and is not an official API.
- Speech recognition runs on your laptop. `auto` also uses Claude Code, which sends
  your project to Anthropic.
- `monitor` only warns; it does not close programs or delete files.
- Arise cannot stop charging itself. To cap it at 80%, use your laptop maker's
  battery tool (for example Lenovo Vantage, MyASUS or Dell Power Manager).
- `auto` waits when the internet drops or a usage limit is hit, then continues.
  Keep the laptop awake: Settings > System > Power > Sleep > Never.
- Arise does not read WhatsApp and never sends on its own. Say "WhatsApp reply",
  give the name and message, check the draft, then press Send yourself.

## Mail (optional)

Create a Google [app password](https://myaccount.google.com/apppasswords), then
set it yourself in PowerShell (never put it in a file in this repository):

    setx ARISE_EMAIL "you@gmail.com"
    setx ARISE_EMAIL_APP_PASSWORD "your-app-password"

Open a new terminal afterwards. Arise reads only the sender and subject.

## Start with Windows

Press Win+R, type `shell:startup`, and create `arise.bat` there:

    cd /d C:\path\to\new-arsie
    uv run --no-sync arise listen

The microphone then stays on for as long as this window is open.
