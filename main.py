import logging
import sys

from agent.agent import Agent
from agent.event import AgentEventType

import asyncio
import click

from ui.tui import TUI, get_console
from utils.logging_config import setup_logging

console = get_console()

class CLI:
    def __init__(self):
        self.agent : Agent | None = None
        self.tui = TUI(console)

    async def run_single(self, message: str)-> str | None:
        async with Agent() as agent:
            self.agent = agent
            return await self._process_messages(message)

    async def _process_messages(self, message: str) -> str | None:
        if not self.agent:
            return None

        assistant_streaming = False
        final_response : str | None = None

        async for event in self.agent.run(message):
            if event.type == AgentEventType.TEXT_DELTA:
                content = event.data.get("content", "")
                if not assistant_streaming:
                    self.tui.begin_assistant()
                    assistant_streaming = True
                self.tui.stream_assistant_delta(content)
            elif event.type == AgentEventType.TEXT_COMPLETE:
                final_response = event.data.get("content")
                if assistant_streaming:
                    self.tui.end_assistant()
                    assistant_streaming = False
            elif event.type == AgentEventType.AGENT_ERROR:
                error = event.data.get("error", "Unknown error")
                console.print(f"\n[error]Error: {error} [/error]")
                if assistant_streaming:
                    assistant_streaming = False
        return final_response


@click.command()
@click.argument("prompt", required=False)
def main(
    prompt: str | None,
):

    setup_logging()
    logger = logging.getLogger(__name__)

    cli = CLI()

    messages = [{
        "role": "user", "content": prompt
    }]
    if prompt:
        logger.debug("[CLI] Starting agent run | prompt_len=%d", len(prompt))
        result = asyncio.run(cli.run_single(prompt))
        # logger.debug(result)  # commented out to avoid logging response content
        if result is None:
            sys.exit(1)
    print("done")

main()