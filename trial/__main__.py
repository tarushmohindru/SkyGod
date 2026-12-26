"""Runs the test set: real tasks, with the real Claude, on this computer.

python -m trial                all the tasks
python -m trial web zip        only the tasks whose type or name contains one of the words
python -m trial --list         show the tasks and the results of the last runs
"""
import argparse
import asyncio
import csv
import ctypes
import json
import os
import re
import shutil
import statistics
import subprocess
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from pynput import keyboard

from skydive import app as app_module
from skydive import models
from skydive.app import App, Console
from skydive.desktop import windows

from .tasks import TASKS, Task

ROOT = Path(__file__).parents[1]
PAGES = Path(__file__).with_name("pages")
FOLDER = ROOT / "logs" / "trial"            # the files of the tasks; made again for each task
WRONG = ROOT / "logs" / "wrong"             # the files of the tasks with a wrong result
RESULTS = ROOT / "logs" / "trials.csv"
FIELDS = ("time", "version", "model", "effort", "type", "task", "result", "seconds", "turns", "note")
# Only a window that a test opened and that has one of these words in its title is closed.
OUR_TITLES = re.compile(r"letter|report|notes|work|sales|shopping|result|prices\.py|steps\.py|"
                        r"serverlog|poster|trial|Bills|photos|Calculator|Settings", re.I)
NOTEPAD_FILES = ("letter.txt", "report.txt", "notes.txt", "work.txt", "result.txt",
                 "serverlog.txt", "shopping.txt")


def windows_now():
    """{handle: title} of the visible windows."""
    found = {}
    if windows:
        def visit(hwnd, _):
            if windows.user32.IsWindowVisible(hwnd):
                title = ctypes.create_unicode_buffer(300)
                windows.user32.GetWindowTextW(hwnd, title, 300)
                if title.value:
                    found[hwnd] = title.value
            return True

        windows.user32.EnumWindows(windows._EnumProc(visit), 0)
    return found


def close_notepad_tabs(hwnd):
    """Close the tabs of our files. Notepad opens its old tabs again at the next start, and it
    shows an error message for each file that is gone."""
    def ours(title):
        return title.removesuffix(" - Notepad").strip("*") in NOTEPAD_FILES

    keys, title = keyboard.Controller(), windows_now().get(hwnd, "")
    while ours(title) and windows.show_window(hwnd, "front"):
        with keys.pressed(keyboard.Key.ctrl):
            keys.tap("w")
        time.sleep(0.4)
        old, title = title, windows_now().get(hwnd, "")
        if title == old:                    # Notepad asks to save it: leave it open
            keys.tap(keyboard.Key.esc)
            break


def clean_notepad():
    """Remove the tabs that an earlier test left. The files must be there, or Notepad shows an
    error message for each of them."""
    before = windows_now()
    if not windows or any(title.endswith("- Notepad") for title in before.values()):
        return                              # Notepad is in use, so leave it
    FOLDER.mkdir(parents=True, exist_ok=True)
    for name in NOTEPAD_FILES:
        (FOLDER / name).touch()
    os.startfile(FOLDER / NOTEPAD_FILES[0])
    time.sleep(3)
    for hwnd, title in windows_now().items():
        if hwnd not in before and title.endswith("- Notepad"):
            close_notepad_tabs(hwnd)
            windows.user32.PostMessageW(ctypes.c_void_p(hwnd), 0x10, 0, 0)  # WM_CLOSE


class Site:
    """The web pages of the tasks, on this computer only. A page sends its state here."""

    def __init__(self):
        outer, self.posts = self, {}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def answer(self, status, body=b""):
                self.send_response(status)
                self.send_header("content-type", "text/html; charset=utf-8")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                page = PAGES / f"{Path(self.path.split('?')[0]).name}.html"
                self.answer(*((200, page.read_bytes()) if page.is_file() else (404,)))

            def do_POST(self):
                body = self.rfile.read(int(self.headers["content-length"]))
                outer.posts[self.path.removeprefix("/post")] = json.loads(body)
                self.answer(200)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"


class Quiet(Console):
    """Nobody answers a question during a test, so the answer is always no."""

    def __init__(self):
        self.questions = 0

    def ask(self, question, stopped):
        self.questions += 1
        return False


class Run:
    """One task: the checks read the result from here."""

    def __init__(self, task, site):
        self.task, self.site = task, site
        self.folder, self.posts = FOLDER, site.posts
        self.reply, self.seen, self.programs = "", set(), []
        self.before = set(windows_now())

    def write(self, name, text):
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        return path

    def read(self, name):
        try:
            return (self.folder / name).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeDecodeError):
            return ""

    def start(self, command):
        self.programs.append(subprocess.Popen(command))

    def titles(self):
        return list(windows_now().values())

    def front(self):
        return windows.front_window()[0] if windows else ""

    def prepare(self):
        self.posts.clear()
        for _ in range(10):                 # a program can keep a file open for a moment
            shutil.rmtree(self.folder, ignore_errors=True)
            if not self.folder.exists():
                break
            time.sleep(0.3)
        self.folder.mkdir(parents=True, exist_ok=True)
        for old in self.folder.iterdir():   # an Explorer window can keep the folder itself
            shutil.rmtree(old) if old.is_dir() else old.unlink()
        self.task.prepare(self)

    def close(self):
        for program in self.programs:
            program.terminate()
        for hwnd, title in windows_now().items():
            if hwnd not in self.before and OUR_TITLES.search(title):
                if title.endswith("- Notepad"):
                    close_notepad_tabs(hwnd)
                windows.user32.PostMessageW(ctypes.c_void_p(hwnd), 0x10, 0, 0)  # WM_CLOSE


def wait_for(check, seconds=2.5):
    """A file can arrive on the disk a moment after the last step."""
    end = time.monotonic() + seconds
    while True:
        if check():
            return True
        if time.monotonic() > end:
            return False
        time.sleep(0.2)


async def do_task(run, args):
    """Give the task to a new session. Return (result, seconds, turns, note)."""
    ui, totals = Quiet(), {}
    app = App(args, ui)
    log = app.log

    def listen(text):
        if match := re.search(r"task time ([\d.]+)s, (\d+) turns", text):
            totals.update(seconds=float(match[1]), turns=int(match[2]))
        run.seen.update(word for title in run.titles() for word in title.split())
        log(text)

    app.log = listen
    session = asyncio.create_task(app.run())
    try:
        while not (app.client and app.client._query):
            if session.done():
                session.result()
                raise RuntimeError("Claude Code did not start")
            await asyncio.sleep(0.05)
        await asyncio.sleep(0.5)
        text = run.task.text.replace("{folder}", str(run.folder)).replace("{site}", run.site.url)
        await app.command(text)
        note = ""
        try:
            await asyncio.wait_for(app.idle.wait(), run.task.limit)
        except asyncio.TimeoutError:
            note = f"more than {run.task.limit} s"
            await app.halt()
        stopped = app.desktop.stop.is_set() and not note
        run.reply = app.reply
        if ui.questions:
            note = (note + f" {ui.questions} question(s) refused").strip()
        if stopped:
            return "stopped", totals.get("seconds", ""), totals.get("turns", ""), note
        correct = not note.startswith("more") and await asyncio.to_thread(
            wait_for, lambda: run.task.check(run))
        return ("correct" if correct else "wrong", totals.get("seconds", run.task.limit),
                totals.get("turns", ""), note)
    finally:
        for listener in app.takeover.listeners:
            listener.stop()
        app.submit(None)
        await asyncio.wait({session}, timeout=5)
        session.cancel()
        await asyncio.gather(session, return_exceptions=True)


def version():
    """The short name of the commit, so that two versions can be compared."""
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, timeout=5,
                              capture_output=True, text=True).stdout.strip()
    except OSError:
        return ""


def save(row):
    RESULTS.parent.mkdir(exist_ok=True)
    new = not RESULTS.exists()
    with RESULTS.open("a", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, FIELDS)
        if new:
            writer.writeheader()
        writer.writerow(row)


def report(count=5):
    """One line for each of the last runs, and the tasks that were not correct in the last one."""
    if not RESULTS.exists():
        return "There are no results yet."
    runs = {}
    with RESULTS.open(encoding="utf-8") as file:
        for row in csv.DictReader(file):
            runs.setdefault((row["time"], row["version"], row["model"], row["effort"]), []).append(row)
    lines = ["", f"{'Run':<20}{'Version':<10}{'Model':<22}{'Correct':<10}{'Median time':<13}Turns"]
    for (start, commit, model, effort), rows in list(runs.items())[-count:]:
        done = [r for r in rows if r["result"] in ("correct", "wrong")]
        good = [r for r in done if r["result"] == "correct"]
        middle = f"{statistics.median(float(r['seconds']) for r in good):.1f} s" if good else "-"
        turns = f"{statistics.mean(int(r['turns']) for r in good if r['turns']):.1f}" if good else "-"
        lines.append(f"{start:<20}{commit:<10}{model.removeprefix('claude-') + ' ' + effort:<22}"
                     f"{f'{len(good)} of {len(done)}':<10}{middle:<13}{turns}")
    kinds = Counter()
    for row in rows:
        kinds[row["type"], row["result"]] += 1
    lines += ["", "Last run:"] + [
        f"  {kind}: {', '.join(f'{n} {result}' for (k, result), n in kinds.items() if k == kind)}"
        for kind in dict.fromkeys(row["type"] for row in rows)]
    lines += [f"  {r['result']}: {r['task']} {r['note']}".rstrip()
              for r in rows if r["result"] != "correct"]
    return "\n".join(lines)


async def run_all(tasks, args):
    site, start = Site(), time.strftime("%Y-%m-%d %H:%M")
    row = {"time": start, "version": version(), "model": args.model, "effort": args.effort}
    for number, task in enumerate(tasks, 1):
        print(f"\n=== {number} of {len(tasks)}: {task.name} ===")
        row |= {"type": task.kind, "task": task.name, "seconds": "", "turns": "", "note": ""}
        if missing := task.needs():
            save(row | {"result": "skipped", "note": f"{missing} is not installed"})
            print(f"Skipped: {missing} is not installed")
            continue
        run = Run(task, site)
        try:
            run.prepare()
            await asyncio.sleep(3 if task.prepare is not Task.prepare else 0)
            result = dict(zip(("result", "seconds", "turns", "note"), await do_task(run, args)))
            if result["result"] == "wrong":     # keep the files: the next task removes them
                shutil.copytree(FOLDER, WRONG / f"{time.strftime('%m%d-%H%M%S')}-{task.name}")
        except Exception as error:
            result = {"result": "error", "note": f"{type(error).__name__}: {error}"[:200]}
        finally:
            run.close()
        save(row | result)
        print(f"--- {task.name}: {result['result']} {result['note']}")
        if result["result"] == "stopped":
            print("You stopped the test.")
            break
        await asyncio.sleep(1)


def main():
    parser = argparse.ArgumentParser(prog="trial", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("words", nargs="*", help="a task type or a part of a task name")
    parser.add_argument("--model")
    parser.add_argument("--effort", choices=list(models.EFFORTS))
    parser.add_argument("--list", action="store_true", help="show the tasks and the last results")
    args = parser.parse_args()
    model, effort = models.load()
    args = argparse.Namespace(
        words=args.words, list=args.list, model=args.model or model, effort=args.effort or effort,
        task=None, talk_key="f9", type_key="f8", whisper="", no_voice=True, quiet=True)
    tasks = [t for t in TASKS if not args.words or any(w in (t.kind, t.name) or w in t.name
                                                       for w in args.words)]
    if args.list:
        for t in tasks:
            print(f"{t.kind:<11}{t.name:<20}{t.text}")
        return print(report())
    app_module.LOG_FILE = ROOT / "logs" / "trials.log"      # not mixed with your own tasks
    print(f"{len(tasks)} tasks with {models.name(args.model)}. Do not use the mouse or the keyboard. "
          "A click or a key stops the test.\nClose private windows: Claude sees the screen.")
    for left in range(5, 0, -1):
        print(f"Start in {left} s", end="\r", flush=True)
        time.sleep(1)
    clean_notepad()
    try:
        asyncio.run(run_all(tasks, args))
    except KeyboardInterrupt:
        pass
    print(report())


if __name__ == "__main__":
    main()
