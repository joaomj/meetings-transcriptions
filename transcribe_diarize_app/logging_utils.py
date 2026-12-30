import logging
from pathlib import Path


def _formatter() -> logging.Formatter:
    return logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def configure_logging() -> logging.Logger:
    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
    handler = logging.StreamHandler()
    handler.setFormatter(_formatter())
    root_logger.addHandler(handler)
    return logging.getLogger("meeting")


logger = configure_logging()


def add_file_log(path: Path) -> logging.Handler:
    """Also writes every log record to `path`, so logs outlive the terminal session."""
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(_formatter())
    logging.getLogger().addHandler(handler)
    return handler


def format_timestamp(seconds: float) -> str:
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, remainder_seconds = divmod(remainder, 60)
    if hours:
        return f"{hours:02}:{minutes:02}:{remainder_seconds:02}"
    return f"{minutes:02}:{remainder_seconds:02}"
