"""Skydive clone: Claude Code controls the desktop, by voice or by text."""
import argparse
import asyncio
import threading
import time

from . import models
from .app import App, Console
from .desktop import Desktop


def self_check(args):
    """Test this computer without Claude and without any mouse or keyboard action."""
    desktop = Desktop(lambda question: False)
    for label, work in (("Screen capture", desktop.grab), ("Control list", desktop.elements),
                        ("Full look", desktop.look)):
        started = time.monotonic()
        value = work()
        extra = f", {len(value)} controls" if label == "Control list" else ""
        print(f"{label}: {(time.monotonic() - started) * 1000:.0f} ms{extra}")
    print("Front window:", desktop.front_window())
    text, _ = desktop.look()
    print(text[:1500])
    if not args.no_voice:
        import sounddevice
        print("Microphone:", sounddevice.query_devices(kind="input")["name"])


async def run_in_terminal(args):
    app = App(args, Console())
    if not args.task:
        threading.Thread(target=app.read_terminal, daemon=True).start()
    await app.run()


def main():
    parser = argparse.ArgumentParser(prog="skydive", description=__doc__)
    parser.add_argument("task", nargs="?", help="do one task, then close")
    parser.add_argument("--model", help="default: the last choice in the selector")
    parser.add_argument("--effort", choices=list(models.EFFORTS))
    parser.add_argument("--talk-key", default="f9", help="the key to hold while you speak")
    parser.add_argument("--type-key", default="f8",
                        help="the key that opens the text field from any app")
    parser.add_argument("--whisper", default="base.en",
                        help="speech model; use 'base' or 'small' for other languages")
    parser.add_argument("--terminal", action="store_true",
                        help="use the terminal and show no window")
    parser.add_argument("--no-voice", action="store_true", help="text input only")
    parser.add_argument("--quiet", action="store_true", help=argparse.SUPPRESS)  # has no effect
    parser.add_argument("--check", action="store_true", help="test this computer, then close")
    args = parser.parse_args()
    model, effort = models.load()
    args.model, args.effort = args.model or model, args.effort or effort
    if args.check:
        return self_check(args)

    if not args.terminal:
        try:
            from .window import run_with_window
        except ImportError as error:
            print(f"The window is off, because PySide6 did not load: {error}")
        else:
            return run_with_window(args)
    try:
        asyncio.run(run_in_terminal(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
