import logging
from typing import AsyncGenerator

from context.manager import ContextManager
from tools.registry import create_default_registry
from .event import AgentEvent, AgentEventType
from client.llm_client import LLMClient
from client.response import StreamEvent, StreamEventType

logger = logging.getLogger(__name__)
class Agent:

    def __init__(self):
        self.client = LLMClient()
        self.context_manager = ContextManager()
        self.tool_registry = create_default_registry()

    async def run(self, message: str):
        # logger.debug("Message - ", str(message))  # commented out: avoid logging input prompt
        logger.debug("[Agent] run() called | message_len=%d", len(message))
        yield AgentEvent.agent_start(message)
        self.context_manager.add_user_message(message)
        final_response : str | None = None
        async for event in self._agentic_loop():
            yield event

            if event.type == AgentEventType.TEXT_COMPLETE:
                final_response = event.data.get("content")
        
        yield AgentEvent.agent_end(final_response)

    async def _agentic_loop(self) -> AsyncGenerator[AgentEvent, None]:
        # messages = [{
        #     "role": "user", "content": "howdy!"
        # }]

        tool_schemas = self.tool_registry.get_schemas()
        response_text = ""
        async for event in self.client.chat_completion(self.context_manager.get_messages(), tools=tool_schemas if tool_schemas else None, stream= True):

            if event.type == StreamEventType.TEXT_DELTA:
                content = event.text_delta.content
                response_text += content
                yield AgentEvent.text_delta(content)

            elif event.type == StreamEventType.ERROR:
                yield AgentEvent.agent_error(event.error or "Unknown error")
        # Only add assistant message if there is actual content; avoid storing empty responses
        if response_text:
            self.context_manager.add_assistant_message(response_text)
            yield AgentEvent.text_complete(response_text)


    async def __aenter__(self) -> Agent:
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        if self.client:
            await self.client.close()
            self.client = None