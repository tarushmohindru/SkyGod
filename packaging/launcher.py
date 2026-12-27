import multiprocessing
import os
import sys


def check_bundle():
    """Exercise imports that --help skips, without taking control of the desktop."""
    from pathlib import Path

    import claude_agent_sdk
    import sounddevice
    from faster_whisper import WhisperModel
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtWidgets import QApplication
    from skygod import window
    from skygod.claude_setup import manifest
    from skygod.style import load_fonts
    from skygod.paths import IS_FROZEN

    if not IS_FROZEN:
        raise RuntimeError("Run this check on a packaged build")
    if sys.platform == "win32":
        from concurrent.futures import ThreadPoolExecutor
        from skygod.windows import start_com
        with ThreadPoolExecutor(1) as worker:
            worker.submit(lambda: start_com().client.GetModule("UIAutomationCore.dll")).result()
    app = QApplication([])
    load_fonts()
    if "Geist" not in QFontDatabase.families():
        raise RuntimeError("Missing Geist font")
    cli = Path(claude_agent_sdk.__file__).parent / "_bundled" / (
        "claude.exe" if sys.platform == "win32" else "claude")
    if cli.exists() or not manifest()["sha256"]:
        raise RuntimeError("Expected a Claude Code download manifest and no embedded CLI")
    print("SkyGod bundle OK")


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if sys.platform == "linux" and (not os.getenv("DISPLAY") or
                                    os.getenv("XDG_SESSION_TYPE") == "wayland"):
        sys.exit("SkyGod currently requires an X11 desktop session on Linux.")
    if sys.argv[1:] == ["--check-bundle"]:
        check_bundle()
    else:
        from skygod.__main__ import main
        main()
