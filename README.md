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

Double-click `start.cmd`, or run:

```powershell
.venv\Scripts\python -m skydive
```

A bar opens at the top of the screen.

| To do this | Do this |
|---|---|
| Type a task | Press F8 in any app, type, press Enter |
| Talk | Hold F9 while you speak, or select the microphone and select it again when you finish |
| Correct Claude during a task | Type or say the correction. Claude waits while you do this |
| Stop | Select the stop button, say "stop", or click or press a key in another app |
| Allow or refuse a step | Select a button below the question |
| Change the model or the effort | Type or say "change the model", and select one. Or name it: "change the model to Opus with high effort" |
| See your usage | Type or say "show my usage". The panel shows the limits of your Claude plan and today's tasks |
| Close a reply or the usage panel | Press F8 and then Esc, or wait 20 seconds |
| Move the bar | Drag it |
| Close the app | Put the mouse on the bar and select the cross |

You can move the mouse while Claude works. Claude continues, and it puts the pointer back for each
click.

The bar is small when it waits, and it grows for text, replies and questions. An orange light on its edge
shows that Claude works. A yellow edge shows that Claude waits for you.

Claude does not see the bar, and its clicks go through the bar. For the same reason, the bar does
not show in your own screenshots.

Options:

- `"Open Notepad and write a haiku"` after `skydive` does one task and then closes.
- `--model claude-opus-5-6 --effort low` sets the model or the effort for this start. Without them, the
  app uses your last choice in the selector, which it keeps in `settings.json`. The first time, it is
  Sonnet 5.6 with low effort.
- `--whisper small` understands languages other than English.
- `--type-key f7` and `--talk-key f10` change the keys. `--no-voice` turns off speech input.
  The app never speaks.
- `--terminal` shows no window and reads tasks from the terminal.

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
- The bar asks you before a click on a button such as Send, Buy, Delete or Install, before typing in
  a terminal, and before Win+R.
- **These checks are not complete.** For example, Enter can send a chat message without a question, and
  a button with an unusual name is not found. Text on a page can also try to mislead Claude. Watch
  the screen, and close private windows: Claude sees the full main screen.

## Limits

- Claude gets separate pictures, not live video, and text, not your voice.
- Only the main screen is used.
- Windows does not let a normal app control apps that run as administrator.

## Measure it with real tasks

`trial` is a fixed set of 24 tasks in six types: office, web, Windows system, coding, media and
utilities. The set uses its own files (in `logs\trial`) and its own web pages on this computer, and it
checks the real result of each task. Run it before and after a change.

```powershell
.venv\Scripts\python -m trial              # all the tasks, about 10 to 15 minutes
.venv\Scripts\python -m trial web zip      # only these types or tasks
.venv\Scripts\python -m trial --list       # the tasks and the last results
```

Claude uses the mouse and the keyboard during the test, and the test uses your plan limits. Close
private windows first. A click or a key stops the test. Nobody answers questions during the test,
so each question gets the answer no. The results are in `logs\trials.csv`. Some browser tabs stay open.

## Tests

`python -m pytest tests` uses the real mouse and keyboard. On Linux, run it in Xvfb with a Python
that has tkinter. `tests/test_agent.py` runs the real Claude Code engine with a scripted model.

The font in the bar is Geist, by Vercel. Its license (SIL Open Font License 1.1) is in
`skydive/fonts/Geist-LICENSE.txt`.
