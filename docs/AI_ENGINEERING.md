# AI Voice Agent Engineering Notes

## What The Agent Does

This project implements a hotel voice assistant. The live runtime in `hotel_agent.py`
streams microphone audio to AWS Bedrock Nova Sonic, receives voice/text responses,
and handles tool calls for guest profile lookup, reservation status, and reservation
updates. The Streamlit viewer in `app.py` reads conversation logs.

## AI Lifecycle

1. User voice enters through `AudioStreamer` in `hotel_agent.py`.
2. Audio chunks are base64 encoded and sent to Nova Sonic by `BedrockStreamManager`.
3. The system prompt defines identity verification, reservation lookup, update
   confirmation, and fallback behavior.
4. Nova Sonic may request tools through `toolUse` events.
5. Tool execution reads or updates DynamoDB tables through the database layer.
6. Tool results are sent back to the model stream.
7. Assistant audio is decoded and played to the user.
8. JSONL telemetry records AI calls, tool calls, and metrics under `logs/`.

## System Prompt Purpose

The system prompt in `src/config.py` keeps hotel policy separate from user input.
It requires identity verification before reservation or billing details, requires
confirmation before reservation changes, and tells the assistant to avoid exposing
secrets or inventing database records.

## Tool Calling Flow

`src/tools.py` accepts model-requested tool names and payloads, validates them with
`src/guardrails.py`, invokes `src/database.py`, logs the result to
`logs/tool_calls.jsonl`, and records latency/success metrics to `logs/metrics.jsonl`.

Supported tools:

- `checkGuestProfileTool`
- `checkReservationStatusTool`
- `updateReservationTool`

## Guardrails

`src/guardrails.py` enforces these basic rules:

- Do not expose or process obvious secrets.
- Require `guestName` for guest and reservation lookups.
- Require `reservationId`, a requested change, and `confirmedByGuest` before
  reservation updates.
- Sanitize sensitive fields from tool results.
- Return a safe fallback when model, API, or tool execution fails.
- Keep system prompt content separate from user input.

## Model Settings

Defaults live in `src/config.py`:

- Provider: `aws-bedrock`
- Model: `amazon.nova-2-sonic-v1:0`
- Region: `us-east-1`
- Temperature: `0.7`
- Top P: `0.9`
- Max tokens: `1024`
- Streaming: enabled

Environment variables can override these values: `BEDROCK_MODEL_ID`,
`AWS_REGION`, `AWS_DEFAULT_REGION`, `BEDROCK_TEMPERATURE`, `BEDROCK_TOP_P`,
`BEDROCK_MAX_TOKENS`, and `BEDROCK_STREAMING`.

## Metrics Tracked

`src/metrics.py` writes JSONL metric events for:

- AI call latency
- Tool call latency
- Total request latency
- Tool call success/failure
- AI call success/failure
- Fallback count
- Model/provider dimensions

## Failure Handling

Tool and model failures are logged with `success=false` and `error_message`.
The agent returns a safe fallback instead of leaking internals or fabricating
state. The live script also prints stream validation and response errors.

## Database Fit

`db_setup.py` creates and seeds two DynamoDB tables:

- `Hotel_Guests`
- `Hotel_Reservations`

`src/database.py` contains the DynamoDB repository used by structured tools and
an in-memory repository used by dry runs.

## AWS Bedrock / Nova Sonic Fit

`hotel_agent.py` uses `BedrockRuntimeClient` and
`invoke_model_with_bidirectional_stream` to stream audio to
`amazon.nova-sonic-v1:0`. `src/main.py --dry-run` does not call AWS; it validates
the local lifecycle, logging, metrics, and guardrails.

## Frontend / Viewer Fit

`app.py` is a Streamlit viewer for conversation logs. It can be extended to read
the JSONL files under `logs/` for AI call, tool call, and metrics inspection.

## Run Locally

Install dependencies:

```bash
pip install -r requirements.txt
```

Run a local dry-run without AWS:

```bash
python -m src.main --dry-run
```

Run the Streamlit viewer:

```bash
streamlit run app.py
```

Run the live voice runtime:

```bash
python -m src.main --voice
```

Seed DynamoDB demo data:

```bash
python db_setup.py
```

## AWS Credentials

The live voice runtime and DynamoDB setup need AWS credentials in the environment,
for example `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, and `AWS_REGION` or
`AWS_DEFAULT_REGION`. Do not hard-code credentials in source files.

