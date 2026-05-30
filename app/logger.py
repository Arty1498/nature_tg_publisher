import logging
import sys

from app.config import get_config


def setup_logger() -> logging.Logger:
    config = get_config()

    app_logger = logging.getLogger("ai_tg_publisher")
    app_logger.setLevel(logging.INFO)

    if app_logger.handlers:
        return app_logger

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    app_logger.addHandler(stream_handler)

    if config.log_file:
        file_handler = logging.FileHandler(config.log_file, encoding="utf-8")
        file_handler.setFormatter(formatter)
        app_logger.addHandler(file_handler)

    return app_logger


logger = setup_logger()
