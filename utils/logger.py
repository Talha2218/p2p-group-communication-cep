"""Per-peer file logging. Logs go to runtime/<name>/logs/peer.log and never
to the terminal (the terminal belongs to the CLI)."""

import logging
import os


def setup_logger(name: str, log_dir: str) -> logging.Logger:
    os.makedirs(log_dir, exist_ok=True)
    logger = logging.getLogger(f"peer.{name}")
    logger.setLevel(logging.DEBUG)
    logger.propagate = False
    if not logger.handlers:
        handler = logging.FileHandler(os.path.join(log_dir, "peer.log"), encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s.%(msecs)03d %(levelname)-7s %(message)s",
                                               "%H:%M:%S"))
        logger.addHandler(handler)
    return logger
