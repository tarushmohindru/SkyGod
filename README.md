# Skydive clone, with Claude

Claude controls your Windows desktop by voice or text. Claude Code is the engine, through the
[Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview).

## Set up (Windows, Python 3.10 or later)

```powershell
cd C:\Usable\code\skyclaude
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m skydive --check
```

`--check` captures the screen and lists the controls. It does not click or type, and it does not
use Claude.

**Sign in.** Set `ANTHROPIC_API_KEY`. For your own use on your own computer, the engine can also
use the sign-in that Claude Code already has (`claude`, then `/login`), and that use counts
against your plan limits. If you give this app to other people, they must use API keys.

## Use

```powershell
.venv\Scripts\python -m skydive                       # voice and text
.venv\Scripts\python -m skydive --no-voice "Open Notepad and write a haiku"
```

| To do this | Do this |
|---|---|
| Talk | Hold F9, speak, release F9 |
| Correct Claude during a task | Hold F9 and say the correction. Claude holds still while you speak |
| Stop | Say "stop", move the mouse, click, or press any key |
| Open a web page | Ask for it. Claude opens the address directly, with no approval box |
| Change the model or effort | `--model claude-sonnet-5-6 --effort low` |
| Use a language other than English | `--whisper small` |

A label at the top of the screen shows what Claude does. It becomes green with the total time when
the task is done, and red when the task stops. Claude does not see this label.

The app keeps the tasks, steps, times and replies in `logs\runs.log`, on this computer only. It does
not keep pictures there. Typed text is cut to 40 characters.

## How it works

1. **Look.** Claude gets one picture and a list of controls, with names and positions, from
   Windows UI Automation. Thus it does not guess where a button is.
2. **Act in groups.** One reply can hold many steps: click, type, press a key, wait for a button.
   A step can name a control that is not open yet.
3. **Watch.** After each step, the app watches the screen many times each second and continues as
   soon as the screen is still. If nothing changed, it sends no new picture.

## Safety

- Claude has no shell or file tools here. It has only the screen, the mouse and the keyboard.
- A box asks you before a click on a button such as Send, Buy, Delete or Install, before typing in
  a terminal, and before Win+R.
- **These checks are not complete.** For example, Enter can send a chat message without a box, and
  a button with an unusual name is not found. Text on a page can also try to mislead Claude. Watch
  the screen, and close private windows: Claude sees the full main screen.

## Limits

- Claude gets separate pictures, not live video, and text, not your voice.
- Only the main screen is used.
- Windows does not let a normal app control apps that run as administrator.

## Tests

`python -m pytest tests` uses the real mouse and keyboard. On Linux, run it in Xvfb with a Python
that has tkinter. `tests/test_agent.py` runs the real Claude Code engine with a scripted model.
