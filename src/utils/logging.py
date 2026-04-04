"""結構化日誌設定。"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone


class JsonFormatter(logging.Formatter):
    """將日誌格式化為 JSON，方便後續分析。"""

    def format(self, record: logging.LogRecord) -> str:
        log_entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "module": record.module,
            "message": record.getMessage(),
        }
        if record.exc_info and record.exc_info[0] is not None:
            log_entry["exception"] = self.formatException(record.exc_info)
        if hasattr(record, "extra_data"):
            log_entry["data"] = record.extra_data
        return json.dumps(log_entry, ensure_ascii=False)


def setup_logging(level: int = logging.INFO) -> logging.Logger:
    """設定並回傳應用程式的根日誌器。"""
    logger = logging.getLogger("trading")
    if logger.handlers:
        return logger

    logger.setLevel(level)

    # 終端輸出：人類可讀格式
    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    console.setFormatter(
        logging.Formatter("[%(asctime)s] %(levelname)-8s %(name)s | %(message)s")
    )
    logger.addHandler(console)

    # 檔案輸出：JSON 格式
    file_handler = logging.FileHandler("trading.log", encoding="utf-8")
    file_handler.setLevel(level)
    file_handler.setFormatter(JsonFormatter())
    logger.addHandler(file_handler)

    return logger


logger = setup_logging()
