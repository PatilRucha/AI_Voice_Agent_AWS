from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json_default(value: Any) -> str:
    return str(value)


class JsonlLogger:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, record: dict[str, Any]) -> None:
        payload = {"timestamp": utc_now_iso(), **record}
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, default=_json_default) + "\n")


class Observability:
    def __init__(self, ai_calls_path: Path, tool_calls_path: Path):
        self.ai_calls = JsonlLogger(ai_calls_path)
        self.tool_calls = JsonlLogger(tool_calls_path)

    def record_ai_call(self, **record: Any) -> None:
        self.ai_calls.write(record)

    def record_tool_call(self, **record: Any) -> None:
        self.tool_calls.write(record)

