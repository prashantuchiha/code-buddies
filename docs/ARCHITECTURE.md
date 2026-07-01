# AI Agent — Architecture

## High-level overview

This repository implements a tiny asynchronous agent that sends user prompts to an LLM client and exposes a streaming event interface for consumers. The CLI (`main.py`) constructs a prompt and runs an async loop that drives the agent. The core pieces are the `LLMClient` (which talks to an AsyncOpenAI-compatible API, here configured for OpenRouter), the streaming `StreamEvent` model, and the `Agent` which converts streaming events into higher-level `AgentEvent`s that downstream code can consume.

## Components and responsibilities

- `main.py`
  - Thin CLI entrypoint. Builds a simple message list from the `prompt` argument and runs the async `run(messages)` function. Currently minimal; intended to drive agent behavior or other runners.

- `agent/agent.py`
  - `Agent` class: owns an `LLMClient` instance and exposes an asynchronous generator `_agentic_loop()` which yields `AgentEvent` records as the model responds. It demonstrates how consumers can be fed streaming text deltas and errors.

- `agent/event.py`
  - `AgentEvent` dataclass and `AgentEventType` enum: small typed wrapper used by the agent to emit lifecycle events (`AGENT_START`, `AGENT_END`, `AGENT_ERROR`) and streaming text events (`TEXT_DELTA`, `TEXT_COMPLETE`). Consumers receive structured records with a `type` and a `data` dict.

- `client/llm_client.py`
  - `LLMClient` encapsulates the external LLM integration via an `AsyncOpenAI` client. It implements `chat_completion(messages, stream=True)` returning an `AsyncGenerator[StreamEvent, None]`. The client supports streaming and non-streaming paths, converts provider-specific chunks into `StreamEvent` objects (text deltas, message-complete events), and implements an exponential backoff retry for common transient errors.

- `client/response.py`
  - Models used to represent streaming output and usage metadata: `TextDelta`, `StreamEventType`, `TokenUsage`, and `StreamEvent`. These are small dataclasses that normalize the LLM provider responses for the rest of the application.

## Data flow (request lifecycle)

1. CLI (`main.py`) accepts a `prompt` argument and constructs `messages = [{"role": "user", "content": prompt}]`.
2. The top-level runner (not fully implemented in the repo) or `Agent` calls `LLMClient.chat_completion(messages, stream=True)`.
3. `LLMClient.chat_completion` opens a connection to the LLM provider, then delegates to either `_stream_response` (stream=True) or `_non_stream_response` (stream=False).
4. For streaming responses, `_stream_response` iterates over the provider's async response generator. For each chunk that contains a content delta, it yields a `StreamEvent` of type `TEXT_DELTA` with a `TextDelta` payload.
5. The `Agent._agentic_loop` consumes the `StreamEvent` generator and maps `StreamEventType.TEXT_DELTA` into `AgentEvent.text_delta(content)` which it yields to its caller. Errors and message completions are similarly converted to `AgentEvent` variants.
6. Consumers of `Agent._agentic_loop` can react to incremental partial text (streamed tokens/deltas) and to lifecycle events (completion, errors, usage).

## Streaming model details

- Streaming path (`_stream_response`): the LLM client's streaming API is iterated with `async for chunk in response:`. Each chunk may contain:
  - `usage` metadata: converted into `TokenUsage` (prompt/completion/total/cached tokens) and cached until completion.
  - `choices[0].delta.content`: when present, the client yields a `StreamEvent` of type `TEXT_DELTA` with a `TextDelta(content=...)` payload.
  - `choices[0].finish_reason`: captured and sent along with the final `StreamEvent` of type `MESSAGE_COMPLETE` after the stream ends.

- Non-streaming path (`_non_stream_response`): the client awaits a single response, extracts the message content (if any) into a `TextDelta`, constructs `TokenUsage` from `response.usage` (if present), and returns a `StreamEvent` of type `MESSAGE_COMPLETE` with the whole content.

- Finalization: after all chunks are processed in `_stream_response`, a final `StreamEvent` with type `MESSAGE_COMPLETE` carries the `finish_reason` and aggregated `usage`.

## Error handling and retry behavior

- `LLMClient.chat_completion` implements retries with exponential backoff for the following exceptions imported from `openai`:
  - `RateLimitError`: retried up to `_max_retries` times (default 3) with sleep times 2**attempt seconds between attempts. After exhausting retries, yields a `StreamEvent` with `type=ERROR` and an error message.
  - `APIConnectionError`: retried under the same backoff policy as RateLimitError.
  - `APIError`: treated as a terminal error — a single `ERROR` `StreamEvent` is yielded and the call returns.

- On any of the terminal error yields, `Agent._agentic_loop` converts `StreamEventType.ERROR` into an `AgentEvent.agent_error(...)` which consumers can handle.

## Extension points and recommendations

- Agent implementations
  - `Agent._agentic_loop` is a minimal example. Add methods to drive multi-step plans, tool invocation, or memory. Consider breaking out a public `run()` method that orchestrates plans and emits `AgentEvent` lifecycle events (start/end/error).

- LLM provider abstraction
  - The `LLMClient` currently uses `AsyncOpenAI` and hardcodes `api_key` and `base_url`. Replace or wrap this with a provider-agnostic interface (for example, an abstract base `BaseLLMClient` with methods `chat_completion`) and implement adapters for other SDKs or HTTP clients.

- Error handling and observability
  - Emit richer error details (HTTP status, body) in `StreamEvent.error` to make debugging easier. Add logging instrumentation and metrics for request latencies and token usage.

- Testing
  - Add unit tests that mock `AsyncOpenAI` responses for streaming and non-streaming paths. Test retry behavior by raising `RateLimitError` and verifying backoff and error emission.

## Security note

The code presently contains a hardcoded API key inside `client/llm_client.py`. This is a high-risk secret leak — remove this key immediately. Prefer using environment variables or a secrets manager. For example:

- Use `os.getenv("OPENAI_API_KEY")` and fail fast with a clear error when unset.
- Never commit secrets to VCS.

## Quickstart / How to run

Assumptions:
- Python 3.11+ is recommended because of typing syntax used in the codebase (e.g., `str | None`).
- The project depends on `openai` (a module exposing `AsyncOpenAI` and the listed exceptions) and `click`. Install dependencies in a virtualenv.

1. Create a virtualenv and install dependencies (example):

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1;
python -m pip install -U pip; pip install openai click asyncio
```

2. Configure your API key and base URL (example PowerShell):

```powershell
$env:OPENAI_API_KEY = "sk-...";
$env:OPENAI_API_BASE = "https://your-openrouter.example/api/v1";
```

3. Remove or replace the hardcoded API key in `client/llm_client.py` (recommended) and update `LLMClient.get_client()` to read from environment variables.

4. Run the CLI:

```powershell
python main.py "Hello world"
```

Notes: `main.run()` is incomplete and the repo currently prints the prompt and calls `asyncio.run(run(messages))` where `run` is empty — implement your desired runner logic or instantiate `Agent` and iterate `await agent._agentic_loop()` in the `run` function.

## Small ASCII sequence diagram (streaming)

User -> main.py: prompt
main.py -> Agent: messages
Agent -> LLMClient: chat_completion(messages, stream=True)
LLMClient -> OpenAI(API): open streaming request
OpenAI -> LLMLClient: chunk (delta content)
LLMClient -> Agent: StreamEvent(TEXT_DELTA, TextDelta)
Agent -> Consumer: AgentEvent(TEXT_DELTA, {content: ...})
(repeat for more chunks)
OpenAI -> LLMClient: final chunk with finish_reason + usage
LLMClient -> Agent: StreamEvent(MESSAGE_COMPLETE, usage, finish_reason)
Agent -> Consumer: AgentEvent(AGENT_END or TEXT_COMPLETE)

## Assumptions and notes

- Messages are plain dictionaries with `role` and `content` keys. No structured prompts, tool calls, or multi-turn memory are implemented yet.
- The repository leans on `AsyncOpenAI` — adapt `LLMClient` if you use a different SDK.
- The CLI runner is a placeholder; the documented flows assume a runner that instantiates `Agent` and reads from its `_agentic_loop` generator.

---

This document should serve as a starting point for maintainers who want to understand the shape of the project, onboard new contributors, or extend the system with additional agents, LLM providers, or tooling integrations.
