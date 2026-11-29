from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Protocol

from .guardrails import Guardrails
from .metrics import MetricsCollector
from .observability import Observability


class HotelRepositoryProtocol(Protocol):
    def get_guest(self, guest_name: str) -> dict[str, Any]: ...

    def get_reservations(
        self, guest_name: str, include_past_stays: bool = False
    ) -> dict[str, Any]: ...

    def update_reservation(
        self,
        reservation_id: str,
        new_room_type: str | None = None,
        new_special_request: str | None = None,
    ) -> dict[str, Any]: ...


class HotelToolProcessor:
    def __init__(
        self,
        repository: HotelRepositoryProtocol,
        guardrails: Guardrails,
        observability: Observability,
        metrics: MetricsCollector,
    ):
        self.repository = repository
        self.guardrails = guardrails
        self.observability = observability
        self.metrics = metrics

    async def process_tool_async(
        self, tool_name: str, tool_content: dict[str, Any]
    ) -> dict[str, Any]:
        return await asyncio.to_thread(self.process_tool, tool_name, tool_content)

    def process_tool(
        self, tool_name: str, tool_content: dict[str, Any]
    ) -> dict[str, Any]:
        started = time.perf_counter()
        payload = self._extract_payload(tool_content)
        decision = self.guardrails.validate_tool_request(tool_name, payload)
        success = False
        result: dict[str, Any]
        try:
            if not decision.allowed:
                result = {"error": decision.reason}
            elif tool_name.lower() == "checkguestprofiletool":
                result = self.repository.get_guest(payload["guestName"])
            elif tool_name.lower() == "checkreservationstatustool":
                result = self.repository.get_reservations(
                    payload["guestName"],
                    include_past_stays=bool(payload.get("includePastStays", False)),
                )
            elif tool_name.lower() == "updatereservationtool":
                result = self.repository.update_reservation(
                    payload["reservationId"],
                    payload.get("newRoomType"),
                    payload.get("newSpecialRequest"),
                )
            else:
                result = {"error": f"Unsupported tool: {tool_name}"}
            success = "error" not in result
            result = self.guardrails.sanitize_tool_result(result)
            return result
        finally:
            latency_ms = (time.perf_counter() - started) * 1000
            self.observability.record_tool_call(
                tool_name=tool_name,
                input=payload,
                tool_result=result,
                latency_ms=round(latency_ms, 2),
                success=success,
                error_message=None if success else result.get("error"),
            )
            self.metrics.timing(
                "tool_call_latency_ms", latency_ms, tool_name=tool_name
            )
            self.metrics.increment(
                "tool_call_success" if success else "tool_call_failure",
                tool_name=tool_name,
            )

    def _extract_payload(self, tool_content: dict[str, Any]) -> dict[str, Any]:
        content = tool_content.get("content", tool_content)
        if isinstance(content, str):
            try:
                return json.loads(content)
            except json.JSONDecodeError:
                return {}
        return dict(content)

