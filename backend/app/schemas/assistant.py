"""Shopping assistant request / response models."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=2000)


class ChatIn(BaseModel):
    messages: list[ChatMessage] = Field(..., min_length=1, max_length=20)

    @model_validator(mode="after")
    def last_is_user(self):
        if self.messages[-1].role != "user":
            raise ValueError("the last message must come from the user")
        return self


class ToolCallOut(BaseModel):
    name: str
    input: dict
    ok: bool
    summary: str


class ChatOut(BaseModel):
    reply: str
    mode: str                         # "llm" or "offline" (rule-based, no LLM)
    tool_calls: list[ToolCallOut]     # what the assistant looked up, in order
    product_ids: list[int]            # listings mentioned in the tool results (for links)
    notice: str | None = None
