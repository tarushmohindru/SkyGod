"""Locate Claude Code or install the native CLI from the SDK wheel used at build time."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile

from platformdirs import user_data_path

CLI = "claude.exe" if sys.platform == "win32" else "claude"


def manifest():
    return json.loads(Path(__file__).with_name("claude.json").read_text(encoding="utf-8"))


def installed():
    # Ignore relative PATH entries, including the working directory on Windows.
    directories = [Path.home() / ".local" / "bin"]
    directories.extend(Path(entry) for entry in os.get_exec_path() if Path(entry).is_absolute())
    for directory in dict.fromkeys(directories):
        candidate = directory / CLI
        if not candidate.is_file() or not os.access(candidate, os.X_OK):
            continue
        try:
            result = subprocess.run([str(candidate), "--version"], timeout=10, capture_output=True,
                                    stdin=subprocess.DEVNULL, text=True, errors="replace")
        except (OSError, subprocess.TimeoutExpired):
            continue
        version = re.match(r"(\d+)\.\d+\.\d+.*Claude Code", result.stdout)
        if result.returncode == 0 and version and int(version[1]) >= 2:
            return candidate
    return None


def download(info, archive):
    index = f"https://pypi.org/pypi/claude-agent-sdk/{info['version']}/json"
    with urlopen(index, timeout=30) as response:
        files = json.load(response)["urls"]
    wheel = next((item for item in files if item["filename"] == info["wheel"]), None)
    if not wheel or not wheel["url"].startswith("https://files.pythonhosted.org/"):
        raise RuntimeError(f"Cannot locate {info['wheel']} on PyPI")
    total = wheel["size"]
    digest = hashlib.sha256()
    received = 0
    with urlopen(wheel["url"], timeout=60) as response, archive.open("wb") as out:
        while block := response.read(1024 * 1024):
            received += len(block)
            if received > total:
                raise ValueError("Unexpected download size")
            digest.update(block)
            out.write(block)
            print(f"\rDownloading Claude Code: {received / total:.0%}", end="", flush=True)
    print()
    if received != total or digest.hexdigest() != wheel["digests"]["sha256"]:
        raise ValueError("Claude SDK download failed integrity checks")


def valid(path, info):
    if not path.is_file() or path.stat().st_size != info["size"]:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == info["sha256"]


def ensure_cli():
    existing = installed()
    if existing:
        return existing
    info = manifest()
    folder = user_data_path("SkyGod", appauthor=False) / "claude" / info["sha256"]
    target = folder / CLI
    if valid(target, info) and os.access(target, os.X_OK):
        return target

    print("Setting up Claude Code for this user...", flush=True)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        archive = Path(tmp) / "sdk.whl"
        staging = Path(tmp) / CLI
        download(info, archive)
        with ZipFile(archive) as wheel:
            member = wheel.getinfo(f"claude_agent_sdk/_bundled/{CLI}")
            if member.file_size != info["size"]:
                raise ValueError("Unexpected Claude Code executable size")
            with wheel.open(member) as source, staging.open("wb") as out:
                shutil.copyfileobj(source, out)
        if not valid(staging, info):
            raise ValueError("Claude Code does not match this SkyGod build")
        staging.chmod(0o755)
        staging.replace(target)
    return target
