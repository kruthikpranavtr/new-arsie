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

## Always on (recommended)

    uv pip install keyring playwright
    uv run --no-sync arise install       # Desktop icon + start with Windows
    uv run --no-sync arise claude-hook   # tell Arise when Claude Code finishes

`arise run` keeps going until you close it: the "Arise" wake word, system alerts
(CPU, RAM, disk, battery, internet), important Gmail (job, internship,
hackathon, win/selected), WhatsApp replies and Claude Code's next step. The
Desktop icon opens its window in Chrome and starts it if needed.

On first start Arise opens its own Chrome window (profile in
`~/.openjarvis/arise/chrome-profile`). Chrome does not let a program drive the
profile you browse with, so sign in once in that window yourself:

- WhatsApp Web: scan the QR code.
- Gmail: sign in, then add your other accounts with "Add another account"
  (Arise reads the first three). Arise never types or stores a password.

WhatsApp: when a message arrives Arise reads it out with a draft reply. Say
"ok" / "seri" to send the draft, "venaam" to skip, or say your own message;
Arise reads it back and sends only after another "ok". This automates WhatsApp
Web, which WhatsApp's terms do not allow, so there is a small risk to the
account.

Claude Code: after each Claude reply Arise suggests the next step. Say "ok" to
send it or say your own; Arise pastes it into the Claude window and presses
Enter. Silence sends nothing. `arise claude-hook --remove` undoes the hook.

Away mode (when you leave the laptop): say "Arise", then "away mode" (or
"veliya poren") and the goal, or type

    uv run --no-sync arise away "finish the login page with tests" --rounds 10

Arise asks ChatGPT for the first instruction and pastes it into the Claude
window. Each time Claude finishes, its reply goes to ChatGPT, and ChatGPT's next
instruction goes back to Claude, without asking you, until ChatGPT answers DONE
or the step limit (default 10) is reached. Say "vandhutten" or run
`arise away --stop` to end it. Sign in to chatgpt.com once in Arise's Chrome
window. Keep the screen unlocked (Windows blocks typing into a locked screen)
and the laptop awake; turning only the display off is fine. Claude still asks
for its own permissions as usual.

Spoken text (WhatsApp messages, Claude steps) goes to the online Tamil voice.

## Run

       uv run --no-sync arise listen
       uv run --no-sync arise web
       uv run --no-sync arise monitor

`arise web` opens the Arise website at http://127.0.0.1:8765 (only this laptop
can reach it): saved chats in a sidebar, answers written as they come, Markdown
and code blocks with Copy, a mic button, and an Activity panel when `arise run`
is going. Chats are kept in `~/.openjarvis/arise/chats`. The Desktop icon opens
it as an app window. Use Chrome or Edge and allow the microphone. Add `--show-heard`
to `arise listen` to see what the mic heard.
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
- `arise listen` alone does not read WhatsApp. `arise run` does, and sends only
  after you say OK.

## Mail by IMAP (optional, instead of Chrome)

    uv run --no-sync arise mail-add you@gmail.com

It asks for a Google app password in the terminal and keeps it in Windows
Credential Manager. Or, the older way:

Create a Google [app password](https://myaccount.google.com/apppasswords), then
set it yourself in PowerShell (never put it in a file in this repository):

    setx ARISE_EMAIL "you@gmail.com"
    setx ARISE_EMAIL_APP_PASSWORD "your-app-password"

Open a new terminal afterwards. Arise reads only the sender and subject.

## Start with Windows

`arise install` adds a shortcut to your Startup folder that runs `arise run`
minimized. The microphone stays on while it runs. Put an icon at
`assets/arise.ico` and run `arise install` again to use it.
