from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


SECRET_PATTERNS = [
    re.compile(r"AKIA[0-9A-Z]{16}"),
    re.compile(r"(?i)(aws_secret_access_key|secret|password|token)\s*[:=]"),
]


@dataclass(frozen=True)
class GuardrailDecision:
    allowed: bool
    reason: str


class Guardrails:
    safe_fallback = (
        "I am sorry, I cannot complete that safely right now. "
        "I can connect you with hotel staff for help."
    )

    def inspect_user_input(self, text: str) -> GuardrailDecision:
        if any(pattern.search(text) for pattern in SECRET_PATTERNS):
            return GuardrailDecision(False, "Input appears to contain a secret.")
        return GuardrailDecision(True, "Input accepted.")

    def validate_tool_request(
        self, tool_name: str, payload: dict[str, Any]
    ) -> GuardrailDecision:
        normalized = tool_name.lower()
        if normalized in {"checkguestprofiletool", "checkreservationstatustool"}:
            if not payload.get("guestName"):
                return GuardrailDecision(False, "guestName is required.")
        if normalized == "updatereservationtool":
            if not payload.get("reservationId"):
                return GuardrailDecision(False, "reservationId is required.")
            if not payload.get("confirmedByGuest"):
                return GuardrailDecision(
                    False,
                    "Guest confirmation is required before modifying reservations.",
                )
            if not (payload.get("newRoomType") or payload.get("newSpecialRequest")):
                return GuardrailDecision(False, "No reservation change was provided.")
        return GuardrailDecision(True, "Tool request accepted.")

    def sanitize_tool_result(self, result: dict[str, Any]) -> dict[str, Any]:
        redacted = dict(result)
        for key in list(redacted):
            if key.lower() in {"password", "token", "secret", "aws_secret_access_key"}:
                redacted[key] = "[REDACTED]"
        return redacted

