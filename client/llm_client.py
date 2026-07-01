import asyncio
import logging
from typing import AsyncGenerator
from client.response import StreamEventType
from client.response import StreamEvent
from client.response import TokenUsage
from client.response import TextDelta
from typing import Any
from openai import AsyncOpenAI, RateLimitError, APIConnectionError, APIError

logger = logging.getLogger(__name__)
class LLMClient:
    def __init__(self):
        self._client : AsyncOpenAI | None = None 
        self._max_retries: int = 3

    def get_client(self) -> AsyncOpenAI:
        if self._client is None:
            self._client = AsyncOpenAI(
                api_key="", #
                base_url="",
            )
        return self._client

    async def close(self) -> None:
        if self._client:
            await self._client.close()
            self._client = None

    def _build_tools(self, tools: list[dict[str, Any]]):
        return [
            {
                "type": "function",
                "function": {
                    "name": tool["name"],
                    "description": tool.get("description", ""),
                    "parameters": tool.get(
                        "parameters",
                        {
                            "type": "object",
                            "properties": {},
                        },
                    ),
                },
            }
            for tool in tools
        ]

    async def chat_completion(self, messages:list[dict[str, Any]], tools: list[dict[str, Any]] | None = None, stream:bool = True,) -> AsyncGenerator[StreamEvent, None]:
        client = self.get_client()

        kwargs = {
            "model": "llama-3.1-8b-instant", # "mistralai/devstral-2512:free",
            "messages": messages,
            "stream": stream,
        }
        if tools:
            kwargs["tools"] = self._build_tools(tools)
            kwargs["tool_choice"] = "auto"
        logger.debug(
            "[LLMClient] Sending request | model=%s | stream=%s | num_messages=%d",
            kwargs.get("model"),
            kwargs.get("stream"),
            len(kwargs.get("messages", [])),
        )
        for attempt in range(self._max_retries + 1):
            try:
                if stream:
                    async for event in self._stream_response(client, kwargs):
                        # logger.debug("event - %s", event.text_delta.content)
                        yield event
                else:
                    event = await self._non_stream_response(client, kwargs)
                    # logger.debug("Non stream event - %s", event.text_delta.content)
                    yield event
                return
            except RateLimitError as e:
                if attempt < self._max_retries:
                    # attempt -> failed
                    wait_time = 2**attempt
                    await asyncio.sleep(wait_time)
                else:
                    yield StreamEvent(
                        type=StreamEventType.ERROR,
                        error=f"Rate limit exceeded: {e}",
                    )
                    return
            except APIConnectionError as e:
                if attempt < self._max_retries:
                    wait_time = 2**attempt
                    await asyncio.sleep(wait_time)
                else:
                    yield StreamEvent(
                        type=StreamEventType.ERROR,
                        error=f"Connection error: {e}",
                    )
                    return
            except APIError as e:
                    yield StreamEvent(
                        type=StreamEventType.ERROR,
                        error=f"API error: {e}",
                    )
                    return
    
    async def _stream_response(self, client:AsyncOpenAI, kwargs: dict[str, Any]) -> AsyncGenerator[StreamEvent, None]:
        response = await client.chat.completions.create(**kwargs)
        usage: TokenUsage | None = None
        finish_reason: str | None = None
        async for chunk in response:
            logger.debug(
                "[LLMClient][stream] chunk | id=%s | model=%s | choices_count=%d | has_usage=%s",
                getattr(chunk, "id", None),
                getattr(chunk, "model", None),
                len(chunk.choices) if chunk.choices else 0,
                hasattr(chunk, "usage") and chunk.usage is not None,
            )

            if hasattr(chunk, "usage") and chunk.usage:
                usage = TokenUsage(
                    prompt_tokens=chunk.usage.prompt_tokens,
                    completion_tokens=chunk.usage.completion_tokens,
                    total_tokens=chunk.usage.total_tokens,
                    cached_tokens=0,
                    # cached_tokens=chunk.usage.prompt_tokens_details.cached_tokens,
                )
                logger.debug(
                    "[LLMClient][stream] usage chunk | prompt_tokens=%d | completion_tokens=%d | total_tokens=%d | cached_tokens=%d",
                    usage.prompt_tokens,
                    usage.completion_tokens,
                    usage.total_tokens,
                    usage.cached_tokens,
                )
            
            if not chunk.choices:
                continue

            choice = chunk.choices[0]
            delta = choice.delta
            logger.info("tool choice %s", delta.tool_calls)

            if choice.finish_reason:
                finish_reason = choice.finish_reason
                logger.debug("[LLMClient][stream] finish_reason=%s", finish_reason)
            
            if delta.content:
                logger.debug("[LLMClient][stream] text_delta | content_len=%d", len(delta.content))
                yield StreamEvent(
                    type=StreamEventType.TEXT_DELTA,
                    text_delta=TextDelta(content=delta.content)
                )

        logger.debug(
            "[LLMClient][stream] MESSAGE_COMPLETE | finish_reason=%s | usage=%s",
            finish_reason,
            usage,
        )
        yield StreamEvent(
            type=StreamEventType.MESSAGE_COMPLETE,
            finish_reason=finish_reason,
            usage=usage
        )


    async def _non_stream_response(self, client:AsyncOpenAI, kwargs: dict[str, Any]) -> StreamEvent:
        response = await client.chat.completions.create(**kwargs)
        logger.debug(
            "[LLMClient][non-stream] response | id=%s | model=%s | num_choices=%d",
            getattr(response, "id", None),
            getattr(response, "model", None),
            len(response.choices) if response.choices else 0,
        )
        choice = response.choices[0]
        message = choice.message

        logger.debug(
            "[LLMClient][non-stream] choice | index=%d | finish_reason=%s | role=%s | content_len=%s",
            choice.index,
            choice.finish_reason,
            getattr(message, "role", None),
            len(message.content) if message.content else 0,
        )

        text_delta = None
        if message.content:
            text_delta = TextDelta(content=message.content)

        usage = None
        if response.usage:
            usage = TokenUsage(
                prompt_tokens=response.usage.prompt_tokens,
                completion_tokens=response.usage.completion_tokens,
                total_tokens=response.usage.total_tokens,
                cached_tokens=response.usage.prompt_tokens_details.cached_tokens,
            )
            logger.debug(
                "[LLMClient][non-stream] usage | prompt_tokens=%d | completion_tokens=%d | total_tokens=%d | cached_tokens=%d",
                usage.prompt_tokens,
                usage.completion_tokens,
                usage.total_tokens,
                usage.cached_tokens,
            )
        logger.debug(
            "[LLMClient][non-stream] MESSAGE_COMPLETE | finish_reason=%s | has_usage=%s",
            choice.finish_reason,
            usage is not None,
        )
        return StreamEvent(
            type=StreamEventType.MESSAGE_COMPLETE,
            text_delta=text_delta,
            finish_reason=choice.finish_reason,
            usage=usage
        )            
            
