# SkyGod

Claude controls your Windows desktop by voice or text. Claude Code is the engine, through the
[Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview).

## Install a release

Download the archive for your system and extract the entire SkyGod directory. Keep
`_internal` beside the executable. You do not need a separate Python installation.
Set your own `ANTHROPIC_API_KEY` environment variable before starting SkyGod.
On first launch, SkyGod looks for Claude Code 2.x or newer in `~/.local/bin` and
on PATH. Windows requires a native `claude.exe`. If none is available, SkyGod
downloads the matching Claude Agent SDK wheel from PyPI (about 170 MB on Windows),
verifies the download, and installs just its Claude Code executable for this user.
The app checks the executable against the SHA-256 recorded at build time.
The temporary download is removed after installation. Allow about 500 MB of free
space during setup. SkyGod keeps its copy under `%LOCALAPPDATA%\SkyGod\claude`
or `~/.local/share/SkyGod/claude` and reuses it across builds with the same CLI.
It leaves your PATH and other Claude installations unchanged.

Run the executable with `--setup-claude` to install or locate Claude Code ahead of
time without creating a session. If the connection fails, restart to retry.
`--help`, `--check` and `--check-bundle` do not download Claude Code.

The first voice session downloads a Whisper model. Use `--no-voice` to skip it.

| Platform | Archive | Start from the extracted folder |
|---|---|---|
| Windows x64 | `SkyGod-Windows-x64.zip` | `.\SkyGod.exe` |
| Linux x64, experimental | `SkyGod-Linux-x64.tar.gz` | `./SkyGod` |

Use `--check-bundle` to check the extracted dependencies without sending a task.
Compare the archive hash against `SHA256SUMS.txt` using `Get-FileHash` on Windows
or `sha256sum` on Linux. The builds are unsigned.

**Linux preview.** Built on Ubuntu 24.04 for an X11 desktop. Wayland is unsupported.
Install the Qt XCB runtime libraries and PortAudio if missing. Click the bar to type.
The Windows-specific F8 shortcut, window management, UI Automation, text reading,
capture exclusion and glass effect are unavailable. Input detection can mistake
automated events for user takeover. Terminal approvals are denied on Linux.
Use a disposable desktop for testing. The instructions below describe Windows.

**Privacy.** Close private windows before giving a task. SkyGod sends screen data
to Claude and saves task text and replies locally. Packaged builds store settings and
logs under `%LOCALAPPDATA%\SkyGod` on Windows and the user's XDG configuration and
state directories on Linux. Source checkouts keep the files in the project directory.

## Set up (Windows, Python 3.10 or later)

```powershell
cd <the folder of this app>
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m skygod --check
```

`--check` captures the screen, lists the windows and the controls, and measures the length of the text
in the front window. It does not click or type, and it does not use Claude.

**Sign in.** Set `ANTHROPIC_API_KEY`. For your own use on your own computer, the engine can also
use the sign-in that Claude Code already has (`claude`, then `/login`), and that use counts
against your plan limits. If you give this app to other people, they must use API keys.

## Use

Double-click `start.cmd`, or run:

```powershell
.venv\Scripts\python -m skygod
```

A bar opens at the top of the screen.

| To do this | Do this |
|---|---|
| Type a task | Press F8 in any app, type, press Enter |
| Talk | Hold F9 while you speak, or select the microphone and select it again when you finish |
| Correct Claude during a task | Type or say the correction. Claude waits while you do this |
| Stop | Select the stop button, say "stop", or click or press a key in another app |
| Let Claude show you something | Ask, for example "show me where I change the font" or "circle the total". Claude draws on the screen |
| Clear the marks | Select the eraser in the bar, press F8 and then Esc, or scroll |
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

The bar and its panels are dark glass: they show a blurred copy of the screen behind them. The bar is
one dark colour when you turn off **Transparency effects** in the Windows settings (Personalization >
Colors), or when Windows is older than Windows 10 version 2004.

Claude does not see the bar, and its clicks go through the bar. For the same reason, the bar does
not show in your own screenshots.

**Marks.** Claude can draw boxes, circles, highlights, arrows, lines and labels on top of your apps.
You can click through them. They stay until you clear them or scroll, until Claude draws again, or until
Claude clicks or types. They hide while a different window is in front. Your screenshots and a shared
screen show the marks.

Options:

- `"Open Notepad and write a haiku"` after `skygod` does one task and then closes.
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

1. **Look.** Each task starts with one picture, the open windows, and a list of controls with names
   and positions from Windows UI Automation. Thus Claude does not guess where a button is.
2. **Act in groups.** One reply can hold many steps: open or close an app, open a page, click, type,
   press a key, scroll, wait. A step can name a control that is not open yet.
3. **Read.** Claude gets the text of a page or a document directly, also the part that is not on the
   screen, when the app gives its text.
4. **Watch.** After each step, the app watches the screen many times each second and continues as
   soon as the screen is still. A wait can end when one of many names appears, or when a text such as
   "Loading" goes away. If nothing changed, the app sends no new picture.
5. **Check the text.** After it types, the app reads the field again when the app permits it. If letters are
   missing, it tells Claude. In Notepad, which loses letters of fast typing, the app pastes the text and
   then puts your clipboard back.
6. **Draw.** To mark a control, Claude gives its name, and the app finds the exact position. For other
   things, Claude gives points in the picture. The app puts each label where it covers the least. Claude
   then gets a picture with the marks, so that it can correct them.

## Safety

- Claude has no shell or file tools here. It has only the screen, the mouse and the keyboard.
- The bar asks you before a click on a button such as Send, Buy, Delete or Install, before Claude
  opens a terminal or types in it, and before Win+R.
- Claude cannot close the window in which this app runs. When Claude closes a different window, that
  app can still ask you to save.
- **These checks are not complete.** For example, Enter can send a chat message without a question, and
  a button with an unusual name is not found. Text on a page can also try to mislead Claude. Watch
  the screen, and close private windows. Each task sends a picture of the monitor with the front window,
  the titles of the open windows, and the controls, also when the task does not need them.

## Limits

- Claude gets separate pictures, not live video, and text, not your voice.
- A picture shows one monitor: the one with the front window. Claude can also ask for a different one.
- Some apps give no control list or no text. Claude then uses only the picture, which is slower.
- Windows does not let a normal app control windows that run as administrator. Claude gets a message
  when such a window is in front.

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
`skygod/fonts/Geist-LICENSE.txt`.

## Build and publish

Use Python 3.14 in a fresh virtual environment on the target operating system.

```sh
python -m pip install -r requirements-dev.txt -c packaging/constraints.txt
python -m PyInstaller packaging/SkyGod.spec
```

The executable and runtime files go in `dist/SkyGod`. The constraints pin the main
dependencies and build tools. Transitive dependencies can still change.

The **SkyGod builds** workflow runs on pull requests, pushes to main, manual runs
and version tags. It tests both platforms and checks each extracted archive.
Download the workflow artifacts to test on clean systems before tagging.
Test a real task, voice input, interruption and approvals under supervision.
Review redistribution terms and third-party notices before public distribution.

Only a pushed version tag publishes a GitHub Release. For example, push
`v0.1.0-beta.1` for a prerelease or `v0.1.0` for a stable release.
Both builds must pass. The release job uses GitHub's built-in token and attaches
both archives and SHA-256 checksums. Do not add your Claude key to CI.
