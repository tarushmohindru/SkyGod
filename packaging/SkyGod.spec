"""Build from the repository root with python -m PyInstaller packaging/SkyGod.spec."""
import hashlib
import json
import sys
from importlib.metadata import distribution
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules, copy_metadata
import claude_agent_sdk

root = Path(SPECPATH).parent
windows = sys.platform == "win32"
backend = "win32" if windows else "xorg"
cli = "claude.exe" if windows else "claude"
bundled = Path(claude_agent_sdk.__file__).parent / "_bundled"

# Pin the exact native executable from this platform's SDK wheel without shipping it.
sdk = distribution("claude-agent-sdk")
tag = next(line.split(": ", 1)[1] for line in sdk.read_text("WHEEL").splitlines()
           if line.startswith("Tag: "))
manifest = Path(workpath) / "claude.json"
with (bundled / cli).open("rb") as stream:
    checksum = hashlib.file_digest(stream, "sha256").hexdigest()
manifest.write_text(json.dumps({
    "version": sdk.version,
    "wheel": f"claude_agent_sdk-{sdk.version}-{tag}.whl",
    "size": (bundled / cli).stat().st_size,
    "sha256": checksum,
}), encoding="utf-8")
data = [
    (str(root / "skygod" / "fonts"), "skygod/fonts"),
    (str(manifest), "skygod"),
]
data += collect_data_files("faster_whisper")
for distribution in ("claude-agent-sdk", "faster-whisper", "ctranslate2", "mcp", "anyio"):
    data += copy_metadata(distribution)

hidden = [
    "anyio._backends._asyncio",
    f"pynput.mouse._{backend}",
    f"pynput.keyboard._{backend}",
    f"pynput._util.{backend}",
]
if not windows:
    # python-xlib loads extension and keysym modules by name.
    hidden += collect_submodules("Xlib")

a = Analysis(
    [str(root / "packaging" / "launcher.py")],
    pathex=[str(root)],
    binaries=collect_dynamic_libs("ctranslate2"),
    datas=data,
    hiddenimports=hidden,
    excludes=["pytest", "tkinter", "PyQt5", "PyQt6"],
)
pyz = PYZ(a.pure)
# Keep stdout and stdin available for --terminal, --check and startup diagnostics.
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="SkyGod",
          console=True, upx=False)
app = COLLECT(exe, a.binaries, a.datas, name="SkyGod", upx=False)
