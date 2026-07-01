from enum import nonmember
from typing import Any

from pyexpat.errors import messages

from prompts.system import get_system_prompt
from dataclasses import dataclass

from utils.text import count_tokens


@dataclass
class MessageItem:
    role: str
    content: str
    token_count: int | None = None

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {"role": self.role}
        if self.content:
            result['content'] = self.content
        return result

class ContextManager:
    def __init__(self) -> None:
        self._system_prompt = get_system_prompt()
        self._model_name = "qwen/qwen3-next-80b-a3b-instruct:free"
        self._messages: list[MessageItem] = []

    def add_user_message(self, content: str) -> None:
        item = MessageItem(
            role='user',
            content=content,
            token_count=count_tokens(content, self._model_name)
        )
        self._messages.append(item)

    def add_assistant_message(self, content: str | None) -> None:
        # Allow None content from downstream; normalize to empty string before token counting
        normalized = content or ""
        item = MessageItem(
            role='assistant',
            content=normalized,
            token_count=count_tokens(normalized, self._model_name)
        )
        self._messages.append(item)

    def get_messages(self) -> list[dict[str, Any]]:
        messages = []

        if self._system_prompt:
            messages.append(
                {
                    "role": "system",
                    "content": self._system_prompt
                }
            )

        for item in self._messages:
            messages.append(item.to_dict())

        return messages