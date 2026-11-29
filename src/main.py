from __future__ import annotations

import argparse
import asyncio
import json

from .agent import HotelVoiceAgent
from .config import AgentConfig, aws_credentials_configured
from .database import HotelRepository, InMemoryHotelRepository
from .guardrails import Guardrails
from .metrics import MetricsCollector
from .observability import Observability
from .tools import HotelToolProcessor


def build_agent(use_dynamodb: bool = False) -> HotelVoiceAgent:
    config = AgentConfig.from_env()
    guardrails = Guardrails()
    observability = Observability(config.ai_calls_log, config.tool_calls_log)
    metrics = MetricsCollector(config.metrics_log)
    repository = HotelRepository(config) if use_dynamodb else InMemoryHotelRepository()
    tools = HotelToolProcessor(repository, guardrails, observability, metrics)
    return HotelVoiceAgent(config, tools, guardrails, observability, metrics)


async def run_dry_run(use_dynamodb: bool = False) -> dict[str, object]:
    agent = build_agent(use_dynamodb=use_dynamodb)
    result = await agent.handle_text_turn(
        "Anna Smith wants to confirm her upcoming reservation.",
        simulate_tool=True,
    )
    return {
        "status": "ok",
        "aws_credentials_configured": aws_credentials_configured(),
        "model_call_contract": agent.model_call_contract(),
        "result": result,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Structured AI voice agent entrypoint")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run a local lifecycle simulation and write JSONL logs.",
    )
    parser.add_argument(
        "--use-dynamodb",
        action="store_true",
        help="Use real DynamoDB tables instead of the local in-memory dry-run data.",
    )
    parser.add_argument(
        "--voice",
        action="store_true",
        help="Start the legacy microphone-to-Nova-Sonic streaming runtime.",
    )
    args = parser.parse_args()

    if args.voice:
        import hotel_agent

        asyncio.run(hotel_agent.main(debug=False))
        return

    if args.dry_run:
        print(json.dumps(asyncio.run(run_dry_run(args.use_dynamodb)), indent=2))
        return

    parser.print_help()


if __name__ == "__main__":
    main()

