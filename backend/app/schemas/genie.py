from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field


class GenieHistoryMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(..., min_length=1, max_length=4000)


class GenieChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1, max_length=4000)
    conversation_id: Optional[str] = Field(default=None, min_length=1, max_length=64)
    history: list[GenieHistoryMessage] = Field(default_factory=list, max_length=20)
    request_id: Optional[str] = Field(default=None, min_length=1, max_length=128)
    input_mode: Literal["text", "voice"] = Field(default="text")
    language: Optional[str] = Field(default=None, max_length=16)
    confirm_order: bool = Field(default=False)
    confirm_high_value: bool = Field(default=False)
    confirmation_id: Optional[str] = Field(default=None, min_length=1, max_length=128)


class ToolCallTrace(BaseModel):
    name: str
    arguments: dict[str, Any]
    ok: bool
    blocked_reason: Optional[str] = None
    status_code: Optional[int] = None


class GenieChatResponse(BaseModel):
    reply: str
    conversation_id: Optional[str] = None
    tool_calls: list[ToolCallTrace] = Field(default_factory=list)
    confirmation_id: Optional[str] = None
    order_preview: Optional[dict[str, Any]] = None
    order_placed: Optional[dict[str, Any]] = None
    requires_confirmation: bool = False
    requires_high_value_reconfirmation: bool = False
    needs_clarification: bool = False
    duplicate_request: bool = False
    warnings: list[str] = Field(default_factory=list)


class ConversationCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Optional[str] = Field(default=None, min_length=1, max_length=140)


class ConversationRenameRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=140)


class ConversationSummary(BaseModel):
    id: str
    title: str
    message_count: int
    created_at: datetime
    updated_at: datetime


class ConversationMessageRead(BaseModel):
    id: int
    role: Literal["user", "assistant"]
    content: str
    input_mode: str = "text"
    metadata: Optional[dict[str, Any]] = None
    created_at: datetime


class ConversationDetail(BaseModel):
    id: str
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[ConversationMessageRead]
