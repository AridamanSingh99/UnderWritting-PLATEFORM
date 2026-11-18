"""Structured logging.

* Application logs are one JSON object per line, which CloudWatch Logs can query directly.
* Logs record event names and identifiers only. Never log document content, decision rationale,
  tokens, or raw agent output. Exception details are logged as the exception type only.
* The 'underwriting.metrics' logger writes CloudWatch Embedded Metric Format (EMF) lines.
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

_CONTEXT_FIELDS = ("event", "request_id", "method", "path", "status", "duration_ms", "assessment_id")
METRICS_LOGGER = "underwriting.metrics"


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in _CONTEXT_FIELDS:
            if hasattr(record, field):
                payload[field] = getattr(record, field)
        if record.exc_info and record.exc_info[0] is not None:
            payload["exc_type"] = record.exc_info[0].__name__
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO", fmt: str = "json") -> None:
    """Configure the root logger once. Safe to call repeatedly (tests create several apps)."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, "_underwriting", False):
            root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stdout)
    handler._underwriting = True  # type: ignore[attr-defined]
    if fmt == "json":
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(level)

    metrics = logging.getLogger(METRICS_LOGGER)
    metrics.propagate = False
    if not any(getattr(h, "_underwriting", False) for h in metrics.handlers):
        metrics_handler = logging.StreamHandler(sys.stdout)
        metrics_handler._underwriting = True  # type: ignore[attr-defined]
        metrics_handler.setFormatter(logging.Formatter("%(message)s"))
        metrics.addHandler(metrics_handler)
    metrics.setLevel(logging.INFO)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"underwriting.{name}")