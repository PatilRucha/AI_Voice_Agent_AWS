from __future__ import annotations

import time
from typing import Any

from .config import AgentConfig, SYSTEM_PROMPT
from .guardrails import Guardrails
from .metrics import MetricsCollector
from .observability import Observability
from .tools import HotelToolProcessor


class HotelVoiceAgent:
    def __init__(
        self,
        config: AgentConfig,
        tools: HotelToolProcessor,
        guardrails: Guardrails,
        observability: Observability,
        metrics: MetricsCollector,
    ):
        self.config = config
        self.tools = tools
        self.guardrails = guardrails
        self.observability = observability
        self.metrics = metrics

    async def handle_text_turn(
        self, user_text: str, simulate_tool: bool = True
    ) -> dict[str, Any]:
        request_started = time.perf_counter()
        decision = self.guardrails.inspect_user_input(user_text)
        if not decision.allowed:
            self.metrics.increment("fallback_count", reason="guardrail")
            return {"response": self.guardrails.safe_fallback, "error": decision.reason}

        ai_started = time.perf_counter()
        tool_result = None
        tool_name = None
        success = True
        error_message = None
        try:
            if simulate_tool:
                tool_name = "checkReservationStatusTool"
                tool_result = await self.tools.process_tool_async(
                    tool_name,
                    {"content": {"guestName": "Anna Smith", "includePastStays": False}},
                )
            response = (
                "I found Anna Smith's upcoming reservation and can help with simple "
                "changes after confirmation."
            )
            return {"response": response, "tool_result": tool_result}
        except Exception as exc:
            success = False
            error_message = str(exc)
            self.metrics.increment("fallback_count", reason="model_or_tool_exception")
            return {"response": self.guardrails.safe_fallback, "error": error_message}
        finally:
            ai_latency_ms = (time.perf_counter() - ai_started) * 1000
            total_latency_ms = (time.perf_counter() - request_started) * 1000
            self.observability.record_ai_call(
                provider=self.config.provider,
                model=self.config.model_id,
                input_type="text" if not self.config.streaming else "voice-or-text",
                system_prompt_name=self.config.system_prompt_name,
                system_prompt_version=self.config.system_prompt_version,
                inference_config={
                    "temperature": self.config.temperature,
                    "top_p": self.config.top_p,
                    "max_tokens": self.config.max_tokens,
                    "streaming": self.config.streaming,
                },
                tool_call_requested=tool_name,
                tool_result=tool_result,
                latency_ms=round(ai_latency_ms, 2),
                success=success,
                error_message=error_message,
            )
            self.metrics.timing(
                "ai_call_latency_ms",
                ai_latency_ms,
                provider=self.config.provider,
                model=self.config.model_id,
            )
            self.metrics.timing("total_request_latency_ms", total_latency_ms)
            self.metrics.increment(
                "ai_call_success" if success else "ai_call_failure",
                provider=self.config.provider,
                model=self.config.model_id,
            )

    def model_call_contract(self) -> dict[str, Any]:
        return {
            "provider": self.config.provider,
            "model": self.config.model_id,
            "system_prompt_name": self.config.system_prompt_name,
            "system_prompt_version": self.config.system_prompt_version,
            "system_prompt": SYSTEM_PROMPT,
            "temperature": self.config.temperature,
            "top_p": self.config.top_p,
            "max_tokens": self.config.max_tokens,
            "streaming": self.config.streaming,
        }

