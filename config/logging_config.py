import sys
import logging
import logging.config
from pathlib import Path

from config.settings import settings, DATA_DIR

LOG_DIR = DATA_DIR / "logs"

def setup_logging():
    """Configure application logging with fallback."""
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        
        # Test write permissions
        test_file = LOG_DIR / ".write_test"
        test_file.touch()
        test_file.unlink()
        
        logging_config = {
            "version": 1,
            "disable_existing_loggers": False,
            
            "formatters": {
                "standard": {
                    "format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
                    "datefmt": "%Y-%m-%d %H:%M:%S",
                },
                "detailed": {
                    "format": "%(asctime)s [%(levelname)s] %(name)s (%(filename)s:%(lineno)d): %(message)s",
                    "datefmt": "%Y-%m-%d %H:%M:%S",
                },
            },
            
            "handlers": {
                "console": {
                    "level": settings.LOG_LEVEL,
                    "class": "logging.StreamHandler",
                    "formatter": "standard",
                    "stream": sys.stderr,  # Use stderr for errors
                },
                "file": {
                    "level": "DEBUG",
                    "class": "logging.handlers.RotatingFileHandler",
                    "formatter": "detailed",
                    "filename": str(LOG_DIR / "crawler.log"),
                    "maxBytes": 10 * 1024 * 1024,
                    "backupCount": 5,
                    "encoding": "utf-8",
                },
            },
            
            "loggers": {
                "": {
                    "handlers": ["console", "file"],
                    "level": "WARNING",
                    "propagate": True,
                },
                "gh_crawler": {
                    "handlers": ["console", "file"],
                    "level": settings.LOG_LEVEL,
                    "propagate": False,
                },
                "httpx": {
                    "handlers": ["file"],  # Don't spam console
                    "level": "WARNING",
                    "propagate": False,
                },
            },
        }

        logging.config.dictConfig(logging_config)
        logger = logging.getLogger("gh_crawler")
        logger.info(f"Logging initialized. Level: {settings.LOG_LEVEL}, Dir: {LOG_DIR}")
        
        return logger
        
    except PermissionError as e:
        return _fallback_logging(f"Permission denied for log directory: {e}")
    except OSError as e:
        return _fallback_logging(f"OS error during logging setup: {e}")
    except Exception as e:
        return _fallback_logging(f"Unexpected error: {e}")

def _fallback_logging(error_msg: str):
    """Fallback to console-only logging."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[logging.StreamHandler(sys.stderr)]
    )
    logger = logging.getLogger("gh_crawler")
    logger.error(f"Logging setup failed: {error_msg}")
    logger.warning("Using console-only fallback logging")
    return logger