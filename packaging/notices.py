"""Include available dependency notices from the isolated CI build environment."""
import shutil
import sys
import sysconfig
from importlib.metadata import distributions
from pathlib import Path


def collect(destination):
    destination.mkdir(exist_ok=True)
    python_license = Path(sys.base_prefix) / "LICENSE.txt"
    if not python_license.exists():
        python_license = Path(sysconfig.get_path("stdlib")) / "LICENSE.txt"
    shutil.copyfile(python_license, destination / "Python.txt")
    packages = []
    for dist in distributions():
        name = dist.metadata["Name"]
        packages.append(f"{name} {dist.version}")
        for item in dist.files or ():
            if not item.parts[0].endswith(".dist-info") or ".." in item.parts:
                continue
            if not (item.name.upper().startswith(("LICENSE", "COPYING", "NOTICE", "AUTHORS"))
                    or "licenses" in item.parts):
                continue
            target = destination / item
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(dist.locate_file(item), target)
    (destination / "build-environment.txt").write_text(
        "\n".join(sorted(packages)) + "\n", encoding="utf-8")


if __name__ == "__main__":
    collect(Path("dist/SkyGod/notices"))
