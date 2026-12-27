import sys
from pathlib import Path

from platformdirs import user_config_path, user_log_path


APP_NAME = "SkyGod"

IS_FROZEN = getattr(sys, "frozen", False)

if IS_FROZEN:
    CONFIG_DIR = user_config_path(APP_NAME, appauthor=False)
    LOG_DIR = user_log_path(APP_NAME, appauthor=False)
else:
    CONFIG_DIR = Path(__file__).resolve().parents[1]
    LOG_DIR = CONFIG_DIR / "logs"


SETTINGS_FILE = CONFIG_DIR / "settings.json"
LOG_FILE = LOG_DIR / "runs.log"