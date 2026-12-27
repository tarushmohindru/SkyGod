# SkyGod

Control your desktop with voice or text. SkyGod uses Claude Code through the
[Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview) to read what's on screen,
click controls, type, or draw arrows and labels to show you where to go.

[Download a release](https://github.com/tarushmohindru/SkyGod/releases) &middot;
[Build status](https://github.com/tarushmohindru/SkyGod/actions/workflows/release.yml) &middot;
[Run from source](#run-from-source) &middot; [Publish a release](#publish-a-release)

> **Before you start**
>
> SkyGod controls your real mouse and keyboard. Close private windows and watch it work.
> A task can send a screenshot, window titles, and control names to Claude. Approval prompts
> catch some sensitive actions, but pressing Enter can send a message without a prompt.

## Quick start

Download the archive for your platform from **Releases**. If no release is available yet,
use the [source instructions](#run-from-source). The packages include Python.
Extract the entire `SkyGod` folder and keep `_internal` beside the executable.

| Platform | Release asset | Support |
|---|---|---|
| Windows x64 | `SkyGod-Windows-x64.zip` | Primary platform |
| Linux x64 | `SkyGod-Linux-x64.tar.gz` | [Experimental, X11 only](#linux-preview) |

The builds are unsigned. To verify a download, compare its hash with the entry in
`SHA256SUMS.txt` on the same release. Run `Get-FileHash .\SkyGod-Windows-x64.zip` in
PowerShell or `sha256sum SkyGod-Linux-x64.tar.gz` on Linux.

### Windows

Open PowerShell **inside the extracted folder**. If `ANTHROPIC_API_KEY` is already set,
skip the first line. Otherwise, enter your own [Anthropic API key](https://platform.claude.com/settings/keys)
at the masked prompt. The key is set for this shell session.

```powershell
$env:ANTHROPIC_API_KEY = [System.Net.NetworkCredential]::new("", (Read-Host "Anthropic API key" -AsSecureString)).Password
.\SkyGod.exe --no-voice
```

Try a first task in a blank Notepad window. Press **F8**, type **Show me where to change
the font without clicking anything**, and press **Enter**. Clear the marks with **F8**, then
**Esc**. To enable voice, close SkyGod and run `.\SkyGod.exe` without `--no-voice`.

### Linux preview

The Linux package is built on Ubuntu 24.04. Use an X11 desktop session. The launcher
rejects Wayland and headless sessions. From the download directory, run these commands
in Bash. Skip the two key setup lines if your API key is already set.

```bash
tar -xzf SkyGod-Linux-x64.tar.gz
cd SkyGod
read -rsp "Anthropic API key: " ANTHROPIC_API_KEY && echo
export ANTHROPIC_API_KEY
./SkyGod --no-voice
```

Click the bar to type. Linux lacks the Windows global F8 shortcut, window management,
UI Automation, direct document reading, capture exclusion, and glass effect.
Automated input can trigger takeover detection. Terminal mode denies approval requests.
Test on a disposable desktop and install the Qt XCB runtime libraries and PortAudio if missing.
The [build workflow](https://github.com/tarushmohindru/SkyGod/blob/main/.github/workflows/release.yml)
lists the Ubuntu packages used in CI.

## What happens on first launch

The Windows ZIP is about **160 MB**. Claude Code and Whisper model weights are separate
from the archive. Download sizes vary by version.

1. SkyGod looks for Claude Code 2.x or newer in `~/.local/bin` and on `PATH`.
   Windows requires a native `claude.exe`. SkyGod also checks its own cached copy.
2. If needed, SkyGod downloads the matching Claude Agent SDK package from PyPI
   (about 170 MB on Windows). It verifies the package and checks the executable against
   the SHA-256 recorded at build time. It installs only the executable for the current
   user and removes the temporary download. Allow about 500 MB of **additional** free
   space during setup. Your `PATH` and existing installations stay unchanged.
3. With voice enabled, SkyGod loads Whisper in the background and downloads the selected
   model if needed. Speech is transcribed locally. Claude receives the transcript.

To update SkyGod, extract the new release into a fresh folder. Settings and logs live
outside the app directory. Releases that use the same Claude Code executable reuse the cache.

### Check an installation

Run these commands from the extracted folder. On Linux, replace `.\SkyGod.exe` with `./SkyGod`.

| Command | What it checks |
|---|---|
| `.\SkyGod.exe --check-bundle` | Loads packaged dependencies and fonts without installing Claude Code. |
| `.\SkyGod.exe --setup-claude` | Finds or installs Claude Code and prints its path without starting a Claude session. |
| `.\SkyGod.exe --check --no-voice` | Captures the screen locally and checks desktop access without clicking, typing, or using Claude. Omit `--no-voice` to check the microphone too. |
| `.\SkyGod.exe --help` | Lists startup options without downloading Claude Code. |

If setup fails, check free disk space and access to `pypi.org` and `files.pythonhosted.org`,
then rerun `--setup-claude`. You can also install Claude Code separately.
Avoid sharing raw `--check` output if it contains private window titles or text.

## Using the Windows bar

| Action | Control |
|---|---|
| Give a task or correction | Press **F8**, type, and press **Enter**. SkyGod pauses while you type. |
| Speak | Hold **F9**, or click the microphone to start and again to finish. |
| Stop a task | Click **Stop**, say "stop" using voice input, or click or press a key in another app. Moving the mouse alone lets the task continue. |
| Approve or deny a step | Use the buttons below the question. |
| Ask for a visual guide | Try "Circle the total" or "Point to the export button." |
| Clear marks | Click the eraser, scroll, or press **F8** then **Esc**. |
| Change model or effort | Say or type "Change the model" or "Switch to Opus with high effort." |
| Check usage | Ask "Show my usage" to see today's tasks and available plan limits. |
| Dismiss a reply or usage panel | Press **F8** then **Esc**, or wait 20 seconds. |
| Move or close the bar | Drag the bar to move it. Hover over it to reveal the close button. |

An orange edge means Claude is working. Yellow means it needs your input.
The bar uses a blurred background when Windows supports it and transparency is enabled.
On supported Windows systems the bar is excluded from screen capture. **Annotations appear
in screenshots and screen shares.** You can click through them. They hide when another
window comes to the front and clear when Claude acts again.

### Launch options

```powershell
.\SkyGod.exe "Open Notepad and write a haiku"
.\SkyGod.exe --model claude-opus-5-6 --effort low
.\SkyGod.exe --whisper small
.\SkyGod.exe --type-key f7 --talk-key f10
.\SkyGod.exe --terminal --no-voice
```

A quoted task runs once and closes the app. The model selector saves your choice in
`settings.json`. The initial default is Sonnet 5.6 with low effort. Command-line overrides
apply to that launch. The default Whisper model is `base.en`. Use `small` for multilingual
input. Terminal mode has no floating bar or annotations.

## How it works

- **Look and read.** On Windows, SkyGod combines a screenshot of the active monitor with
  window titles and named controls from UI Automation. Claude can request another monitor,
  zoom in, or read off-screen document text when an app exposes it.
- **Act and verify.** Claude can group up to 25 steps. SkyGod resolves controls as each step
  runs and watches for changes. When a field exposes its contents, a detected typing mismatch
  stops the batch. For longer Notepad entries, SkyGod tries to paste and restore the clipboard.
- **Draw.** Claude can mark named controls or screen coordinates with boxes, circles,
  highlights, arrows, lines, and labels. It receives a screenshot of the result to check placement.

## Safety and local data

SkyGod gives Claude desktop tools without direct shell or file tools. On Windows, it asks
for approval for recognized sensitive buttons, certain terminal actions, and shortcuts
such as **Win+R**. These checks depend on the application and its labels. A page or document
can contain misleading instructions. Review the target window before approving a step.
Windows can block input to apps running as administrator.

`runs.log` contains tasks, voice transcripts, step descriptions, timings, and replies in
plain text. The log omits screenshots. Typed action previews are limited to 40 characters,
but full tasks and replies can still contain sensitive information.

| Data | Windows package | Linux package (default XDG paths) |
|---|---|---|
| Settings | `%LOCALAPPDATA%\SkyGod\settings.json` | `~/.config/SkyGod/settings.json` |
| Activity log | `%LOCALAPPDATA%\SkyGod\Logs\runs.log` | `~/.local/state/SkyGod/log/runs.log` |
| Managed Claude Code | `%LOCALAPPDATA%\SkyGod\claude\` | `~/.local/share/SkyGod/claude/` |

## Run from source

Use Python 3.14 to match the release builds. From the repository root on Windows, run the following commands.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt -c packaging/constraints.txt
python -m pip check
python -m skygod --check --no-voice
python -m skygod
```

You can also launch the Windows source checkout with `start.cmd` after setting up `.venv`.
Source runs use the SDK's bundled CLI and keep `settings.json` and `logs/runs.log` in the
repository. The first-run installer and `--check-bundle` are specific to packaged builds.

For personal use on your own computer, the engine can also use an existing Claude Code
sign-in (`claude`, then `/login`). That usage counts against your plan. People using
distributed copies should use their own API keys.

### Tests and real desktop trials

Run the same tests as CI without controlling the mouse or keyboard.

```sh
python -m pytest -q tests/test_models.py tests/test_usage.py tests/test_trial.py tests/test_release.py tests/test_claude_setup.py
```

**The full suite uses real desktop input.** Run `python -m pytest tests` in an isolated
desktop session. On Linux use Xvfb and a Python installation with tkinter.
`tests/test_agent.py` runs Claude Code with a scripted model.

The Windows benchmark covers 24 tasks across office, web, system, coding, media, and
utilities. List the tasks and previous results before running them.

```powershell
python -m trial --list
python -m trial web zip
python -m trial
```

Live trials use Claude, control the mouse and keyboard, and can leave browser tabs open.
Close private windows first. Click or press a key to stop. Approval requests are denied
automatically. The runner recreates `logs/trial` and writes results to `logs/trials.csv`.

## Publish a release

The [SkyGod builds workflow](https://github.com/tarushmohindru/SkyGod/actions/workflows/release.yml)
builds Windows and Linux separately. It runs selected tests, packages the app with
PyInstaller, includes dependency notices, and checks each extracted archive with
`--help`, `--check-bundle`, and `--setup-claude`. CI needs no Anthropic API key.

| Trigger | Result |
|---|---|
| Pull request, push to `main`, or manual run | Builds both archives and stores workflow artifacts for seven days. No release is published. |
| Push a tag such as `v0.1.0-beta.1` | Publishes a prerelease after both builds pass. |
| Push a tag such as `v0.1.0` | Publishes a stable release after both builds pass. |

1. Push the reviewed commit to `main`. Open **Actions &rarr; SkyGod builds** and download both
   artifacts from the successful run. Extract the workflow artifact first, then the release archive inside.
2. Test the packages on clean desktops, including one without Claude Code. Check first-run
   setup, a real task, voice input, interruption, and approvals. Review redistribution terms
   and third-party notices before publishing.
3. From the tested commit, push one unused version tag. These commands publish a beta.

```sh
git tag v0.1.0-beta.1
git push origin v0.1.0-beta.1
```

The tag triggers a fresh build. The release job uses GitHub's built-in token to publish
both archives and `SHA256SUMS.txt` on the [Releases page](https://github.com/tarushmohindru/SkyGod/releases).
Use a new stable tag when the beta is ready for general release.

To reproduce a build locally, activate the development environment on the target OS
and run `python -m PyInstaller packaging/SkyGod.spec` followed by `python packaging/notices.py`.
The output is in `dist/SkyGod`. The constraints pin the main dependencies and build tools.
Transitive dependencies can still change.

The bar uses [Geist by Vercel](https://github.com/vercel/geist-font), distributed under
the [SIL Open Font License 1.1](skygod/fonts/Geist-LICENSE.txt).
