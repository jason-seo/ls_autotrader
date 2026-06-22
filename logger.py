# -*- coding: utf-8 -*-
import sys
from pathlib import Path
from loguru import logger


def setup_logger(log_dir="logs", gui_sink=None):
    Path(log_dir).mkdir(exist_ok=True)
    logger.remove()
    logger.add(sys.stderr, level="INFO",
        format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | {message}")
    logger.add(f"{log_dir}/autotrader_{{time:YYYYMMDD}}.log",
        level="DEBUG", rotation="00:00", retention="30 days",
        encoding="utf-8",
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{function}:{line} - {message}")
    if gui_sink is not None:
        logger.add(gui_sink, level="INFO",
                   format="{time:HH:mm:ss} | {level: <7} | {message}")
    return logger