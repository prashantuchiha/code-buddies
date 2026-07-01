import logging
import logging.config
from datetime import datetime
from pathlib import Path

LOG_DIR = Path("logs")
LOG_DIR.mkdir(exist_ok=True)
MAX_LOG_FILES = 2

timestamp = datetime.now().strftime(
    "%d_%m_%Y_%H_%M_%S"
)

LOG_FILE = LOG_DIR / f"{timestamp}.log"
def cleanup_old_logs():
    log_files = sorted(LOG_DIR.glob("*.log"),
                       key=lambda f: f.stat().st_mtime
                       )
    while len(log_files) >= MAX_LOG_FILES:
        oldest = log_files.pop(0)
        oldest.unlink()


LOGGING_CONFIG = {
    "version": 1,
    "disable_existing_loggers": False,

    "formatters": {
        "standard": {
            "format": (
                "%(asctime)s | %(levelname)s | "
                "%(name)s | %(filename)s:%(lineno)d | "
                "%(message)s"
            )
        }
    },

    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "standard",
            "level": "ERROR",
        },

        "file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(LOG_FILE),
            "maxBytes": 10 * 1024 * 1024,
            "backupCount": 5,
            "formatter": "standard",
            "level": "DEBUG",
        },
    },

    "root": {
        "handlers": ["console", "file"],
        "level": "DEBUG",
    },
}


def setup_logging():
    cleanup_old_logs()
    logging.config.dictConfig(LOGGING_CONFIG)