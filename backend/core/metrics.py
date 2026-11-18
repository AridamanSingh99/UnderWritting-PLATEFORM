"""CloudWatch metrics through Embedded Metric Format (EMF).

Each call writes one JSON line to stdout. The CloudWatch agent ships it to Logs, and CloudWatch
extracts the metric. No IAM cloudwatch:PutMetricData permission is needed.
"""

from __future__ import annotations

import json
import logging
import time

from backend.core.logging_utils import METRICS_LOGGER

_metrics = logging.getLogger(METRICS_LOGGER)


def emit_metric(
    namespace: str,
    name: str,
    value: float,
    unit: str = "Count",
    dimensions: dict[str, str] | None = None,
) -> None:
    dims = dimensions or {}
    document = {
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [
                {
                    "Namespace": namespace,
                    "Dimensions": [list(dims)],
                    "Metrics": [{"Name": name, "Unit": unit}],
                }
            ],
        },
        name: value,
        **dims,
    }
    _metrics.info(json.dumps(document))