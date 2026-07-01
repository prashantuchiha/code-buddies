# Current Application State

## Overview

This project is a small asynchronous terminal-based AI agent prototype. It accepts a prompt from the command line, creates an `Agent`, streams a response from an OpenAI-compatible chat completion endpoint through OpenRouter, and prints assistant text deltas in a Rich-powered terminal UI.

The codebase currently has the pieces for a larger agent architecture: an LLM client, normalized stream events, higher-level agent events, a terminal UI, prompt/context helpers, and token counting utilities. The active end-to-end path is still minimal and some supporting modules are scaffolded but not fully integrated.

## What It Does Today

When run with a prompt, the application:

1. Starts from `main.py` through a Click command.
2. Creates a `CLI` instance with a Rich `TUI`.
3. Opens an async `Agent` context.
4. Emits agent lifecycle events.
5. Calls the LLM client in streaming mode.
6. Converts provider stream chunks into internal events.
7. Prints assistant text as it arrives.
8. Returns the completed assistant response when streaming finishes.

The current agent does not yet use the prompt passed from the CLI inside the model request. `Agent.run(message)` receives the CLI prompt and emits it in `AGENT_START`, but `_agentic_loop()` currently sends a hardcoded user message of `"howdy!"` to the model.

## Main Components

### `main.py`

`main.py` is the CLI entrypoint.

- Defines a Click command with one optional `prompt` argument.
- Creates a `CLI` object.
- Runs `CLI.run_single(prompt)` with `asyncio.run(...)` when a prompt is provided.
- Prints `done` after the run completes.

The `CLI` class is responsible for connecting the agent event stream to the terminal UI.

### `agent/agent.py`

`Agent` owns an `LLMClient` and exposes the main async event stream.

- `run(message)` emits `AGENT_START`, delegates to `_agentic_loop()`, captures the final text from `TEXT_COMPLETE`, then emits `AGENT_END`.
- `_agentic_loop()` calls `LLMClient.chat_completion(..., stream=True)`.
- Streaming text deltas are accumulated and emitted as `AgentEvent.text_delta(...)`.
- Errors from the LLM client are converted into `AgentEvent.agent_error(...)`.
- After streaming completes, the accumulated response is emitted as `TEXT_COMPLETE`.
- The async context manager closes the LLM client when the agent exits.

Current limitation: `_agentic_loop()` ignores the `message` passed into `run()` and uses a hardcoded message list.

### `agent/event.py`

This file defines the higher-level event contract emitted by the agent.

Event types:

- `AGENT_START`
- `AGENT_END`
- `AGENT_ERROR`
- `TEXT_DELTA`
- `TEXT_COMPLETE`

Each event is represented by `AgentEvent`, a dataclass with a `type` and a `data` dictionary. Class methods provide consistent constructors for each event shape.

### `client/llm_client.py`

`LLMClient` wraps the external model provider.

- Lazily creates an `AsyncOpenAI` client.
- Uses OpenRouter as the base URL.
- Uses the model `arcee-ai/trinity-large-preview:free`.
- Supports streaming and non-streaming chat completions.
- Converts SDK responses into normalized `StreamEvent` records.
- Retries `RateLimitError` and `APIConnectionError` with exponential backoff.
- Converts terminal API failures into error events.

Security note: this file currently contains a hardcoded API key. That should be moved to an environment variable or secret manager before further development or sharing.

### `client/response.py`

This module defines normalized response models for the LLM client.

- `TextDelta`: wraps streamed text content.
- `StreamEventType`: identifies text deltas, completed messages, and errors.
- `TokenUsage`: stores token usage metadata.
- `StreamEvent`: represents a normalized provider event.

These objects keep provider-specific response shapes out of the agent and UI layers.

### `ui/tui.py`

The terminal UI uses Rich.

- Defines a shared Rich theme.
- Provides a singleton-style console through `get_console()`.
- Prints an `Assistant` rule when assistant streaming begins.
- Prints streamed content as raw text with markup disabled.
- Ends the assistant section with a newline.

### `context/manager.py`

`ContextManager` appears intended to manage conversation state and system prompts.

- Stores a generated system prompt.
- Tracks user and assistant messages as `MessageItem` objects.
- Counts tokens for added messages.
- Builds OpenAI-style message dictionaries.

Current limitation: `get_messages()` builds the message list but does not return it. The context manager is also not currently wired into `Agent` or `LLMClient`.

### `prompts/system.py`

This module builds a system prompt from several sections:

- Agent identity and role.
- `AGENTS.md` behavior expectations.
- Security guidelines.
- Operational workflow guidance.

The prompt is currently used by `ContextManager`, but `ContextManager` is not in the active CLI-to-agent flow yet.

### `utils/text.py`

Token utility helpers.

- Uses `tiktoken.encoding_for_model(...)` when possible.
- Falls back to `cl100k_base`.
- Provides a rough character-based estimate if tokenization is unavailable.

## Runtime Flow

```text
User
  -> main.py Click command
  -> CLI.run_single(prompt)
  -> async with Agent()
  -> CLI._process_messages(prompt)
  -> Agent.run(message)
  -> AgentEvent.AGENT_START
  -> Agent._agentic_loop()
  -> LLMClient.chat_completion(messages, stream=True)
  -> AsyncOpenAI chat.completions.create(...)
  -> provider streaming chunks
  -> StreamEvent.TEXT_DELTA
  -> AgentEvent.TEXT_DELTA
  -> TUI.stream_assistant_delta(content)
  -> AgentEvent.TEXT_COMPLETE
  -> AgentEvent.AGENT_END
```

## Streaming Flow

1. `LLMClient._stream_response()` opens a streaming chat completion request.
2. Each provider chunk is inspected for usage, finish reason, and text content.
3. If `choice.delta.content` exists, the client yields `StreamEvent(TEXT_DELTA)`.
4. `Agent._agentic_loop()` appends each delta to `response_text`.
5. The agent yields `AgentEvent(TEXT_DELTA)` for the CLI.
6. The CLI starts the assistant UI section on the first delta.
7. The TUI prints each delta immediately.
8. When the provider stream ends, the client yields `MESSAGE_COMPLETE`.
9. The agent emits `TEXT_COMPLETE` with the accumulated response.
10. `Agent.run()` emits `AGENT_END` with the final response.

## Error Flow

```text
LLM provider error
  -> LLMClient catches provider exception
  -> StreamEvent.ERROR
  -> AgentEvent.AGENT_ERROR
  -> CLI prints formatted terminal error
```

Retry behavior:

- Rate limits are retried up to 3 times.
- Connection errors are retried up to 3 times.
- API errors are treated as terminal failures.
- Retry waits use exponential backoff: `2 ** attempt` seconds.

## Current Gaps

- The CLI prompt is not passed into the actual LLM message list.
- Conversation context and the generated system prompt are not wired into the active agent flow.
- `ContextManager.get_messages()` does not return its built message list.
- The API key is hardcoded in `client/llm_client.py`.
- Token usage from `MESSAGE_COMPLETE` is not propagated into `AgentEvent.agent_end(...)`.
- There are no tests in the current repository.
- The package imports appear to rely on the current working directory and may need cleanup if the project is packaged or run from another location.

## Likely Next Steps

1. Pass the user prompt from `Agent.run(message)` into `_agentic_loop()`.
2. Wire `ContextManager` into `Agent` so system prompts and message history are used.
3. Return messages from `ContextManager.get_messages()`.
4. Move provider configuration and API keys into environment variables.
5. Add focused tests for streaming conversion, agent event conversion, retry behavior, and CLI event handling.
6. Decide whether this is a one-shot CLI assistant or a multi-turn interactive terminal app, then shape the agent loop around that product direction.
