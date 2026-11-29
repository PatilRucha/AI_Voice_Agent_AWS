from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from .observability import JsonlLogger


class MetricsCollector:
    def __init__(self, metrics_path: Path):
        self.logger = JsonlLogger(metrics_path)
        self.counts: Counter[str] = Counter()

    def increment(self, name: str, amount: int = 1, **dimensions: Any) -> None:
        self.counts[name] += amount
        self.logger.write(
            {
                "metric": name,
                "value": amount,
                "total": self.counts[name],
                "dimensions": dimensions,
            }
        )

    def timing(self, name: str, latency_ms: float, **dimensions: Any) -> None:
        self.logger.write(
            {
                "metric": name,
                "latency_ms": round(latency_ms, 2),
                "dimensions": dimensions,
            }
        )

