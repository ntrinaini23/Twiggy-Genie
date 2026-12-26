import re
from datetime import datetime, timezone
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.agent.genie import GenieAgent, GenieError
from app.agent.mcp_client import MCPToolClient
from app.config import get_settings
from app.database import SessionLocal, get_db
from app.dependencies import bearer_scheme, get_current_user
from app.models.conversation import Conversation, ConversationMessage
from app.models.user import User
from app.schemas.genie import (
    ConversationCreateRequest,
    ConversationDetail,
    ConversationMessageRead,
    ConversationRenameRequest,
    ConversationSummary,
    GenieChatRequest,
    GenieChatResponse,
    GenieHistoryMessage,
)
from app.services.orders import as_utc

router = APIRouter(prefix="/api/genie", tags=["genie"])


def generate_conversation_title(first_message: str) -> str:
    """Create a concise, readable conversation title from the user's opening prompt."""
    cleaned = re.sub(r"\s+", " ", first_message.strip())
    # Strip common conversational lead-ins for crisp sidebar titles.
    cleaned = re.sub(
        r"^(?:hi|hello|hey|please|can you|could you|i want to|i want|find me|show me|give me|search for)\s+",
        "",
        cleaned,
        flags=re.IGNORECASE,
    ).strip(" .,!?")
    if not cleaned:
        return "New Chat"
    title = cleaned[:54].rstrip()
    if len(cleaned) > 54:
        title = title.rsplit(" ", 1)[0] if " " in title else title
        title += "…"
    return title[0].upper() + title[1:]


def _get_owned_conversation(db: Session, user_id: str, conversation_id: str) -> Conversation:
    conv = db.scalar(
        select(Conversation)
        .options(selectinload(Conversation.messages))
        .where(Conversation.id == conversation_id.strip(), Conversation.user_id == user_id)
    )
    if conv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    return conv


@router.get("/conversations", response_model=list[ConversationSummary])
def list_conversations(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    search: Optional[str] = Query(default=None, max_length=100),
) -> list[ConversationSummary]:
    """List the authenticated user's persisted conversations (newest updated first)."""
    stmt = (
        select(Conversation)
        .where(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc())
        .limit(100)
    )
    convs = db.scalars(stmt).all()
    if not convs:
        return []

    conv_ids = [c.id for c in convs]
    counts = dict(
        db.execute(
            select(ConversationMessage.conversation_id, func.count(ConversationMessage.id))
            .where(ConversationMessage.conversation_id.in_(conv_ids))
            .group_by(ConversationMessage.conversation_id)
        ).all()
    )

    if search and search.strip():
        q = search.strip().lower()
        matching_by_msg = set(
            db.scalars(
                select(ConversationMessage.conversation_id)
                .where(
                    ConversationMessage.conversation_id.in_(conv_ids),
                    func.lower(ConversationMessage.content).like(f"%{q}%"),
                )
                .distinct()
            ).all()
        )
        convs = [c for c in convs if q in c.title.lower() or c.id in matching_by_msg]

    return [
        ConversationSummary(
            id=c.id,
            title=c.title,
            message_count=int(counts.get(c.id, 0)),
            created_at=as_utc(c.created_at),
            updated_at=as_utc(c.updated_at),
        )
        for c in convs
    ]


@router.post("/conversations", response_model=ConversationSummary, status_code=status.HTTP_201_CREATED)
def create_conversation(
    payload: ConversationCreateRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ConversationSummary:
    """Create a fresh empty conversation scoped strictly to the authenticated user."""
    title = (payload.title or "New Chat").strip() or "New Chat"
    conv = Conversation(user_id=current_user.id, title=title)
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return ConversationSummary(
        id=conv.id,
        title=conv.title,
        message_count=0,
        created_at=as_utc(conv.created_at),
        updated_at=as_utc(conv.updated_at),
    )


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def get_conversation(
    conversation_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ConversationDetail:
    """Load full persisted message history for one owned conversation."""
    conv = _get_owned_conversation(db, current_user.id, conversation_id)
    return ConversationDetail(
        id=conv.id,
        title=conv.title,
        created_at=as_utc(conv.created_at),
        updated_at=as_utc(conv.updated_at),
        messages=[
            ConversationMessageRead(
                id=m.id,
                role=m.role,  # type: ignore[arg-type]
                content=m.content,
                input_mode=m.input_mode,
                metadata=m.metadata_json,
                created_at=as_utc(m.created_at),
            )
            for m in sorted(conv.messages, key=lambda x: x.id)
        ],
    )


@router.patch("/conversations/{conversation_id}", response_model=ConversationSummary)
def rename_conversation(
    conversation_id: str,
    payload: ConversationRenameRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ConversationSummary:
    """Rename an owned conversation."""
    cleaned = payload.title.strip()
    if not cleaned:
        raise HTTPException(status_code=422, detail="Title must not be empty.")
    conv = _get_owned_conversation(db, current_user.id, conversation_id)
    conv.title = cleaned
    conv.updated_at = datetime.now(timezone.utc)
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return ConversationSummary(
        id=conv.id,
        title=conv.title,
        message_count=len(conv.messages),
        created_at=as_utc(conv.created_at),
        updated_at=as_utc(conv.updated_at),
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_200_OK)
def delete_conversation(
    conversation_id: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, str]:
    """Delete an owned conversation and all its messages."""
    conv = _get_owned_conversation(db, current_user.id, conversation_id)
    db.delete(conv)
    db.commit()
    return {"status": "deleted", "id": conversation_id}


@router.post("/chat", response_model=GenieChatResponse)
async def genie_chat(
    payload: GenieChatRequest,
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> GenieChatResponse:
    """Conversational AI ordering endpoint connected to the 8 MCP tools at /mcp.

    Persists messages strictly inside the authenticated user's Conversation.
    """
    if credentials is None or not credentials.credentials.strip():
        raise HTTPException(
            status_code=401,
            detail="Missing or invalid Authorization Bearer header.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    settings = get_settings()
    session_factory = getattr(request.app.state, "db_session_factory", SessionLocal)
    gemini_client = getattr(request.app.state, "gemini_client", None)

    # Load or create owned conversation and assemble DB history when caller didn't pass one.
    conv_id: str
    effective_history = list(payload.history)
    with session_factory() as db:
        if payload.conversation_id:
            conv = _get_owned_conversation(db, current_user.id, payload.conversation_id)
            conv_id = conv.id
            if not effective_history and conv.messages:
                effective_history = [
                    GenieHistoryMessage(role=m.role, content=m.content)  # type: ignore[arg-type]
                    for m in sorted(conv.messages, key=lambda x: x.id)[-18:]
                ]
        else:
            conv = Conversation(
                user_id=current_user.id,
                title=generate_conversation_title(payload.message),
            )
            db.add(conv)
            db.commit()
            db.refresh(conv)
            conv_id = conv.id

    agent_payload = payload.model_copy(update={"history": effective_history, "conversation_id": conv_id})

    mcp_client = MCPToolClient(
        bearer_token=credentials.credentials.strip(),
        mcp_url=settings.mcp_server_url,
        asgi_app=None if settings.mcp_server_url.strip() else request.app,
        timeout_seconds=settings.gemini_timeout_seconds,
    )

    agent = GenieAgent(
        gemini_client=gemini_client,
        mcp_client=mcp_client,
        session_factory=session_factory,
    )

    try:
        response = await agent.run(current_user, agent_payload)
    except GenieError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    # Persist user + assistant messages (skip on duplicate request replay to prevent double rows).
    if not response.duplicate_request:
        with session_factory() as db:
            conv = db.scalar(
                select(Conversation)
                .options(selectinload(Conversation.messages))
                .where(Conversation.id == conv_id, Conversation.user_id == current_user.id)
            )
            if conv is not None:
                if conv.title == "New Chat" and len(conv.messages) == 0:
                    conv.title = generate_conversation_title(payload.message)
                now = datetime.now(timezone.utc)
                conv.updated_at = now
                db.add(
                    ConversationMessage(
                        conversation_id=conv.id,
                        role="user",
                        content=payload.message,
                        input_mode=payload.input_mode,
                        created_at=now,
                    )
                )
                meta = {
                    "tool_calls": [t.model_dump() for t in response.tool_calls],
                    "confirmation_id": response.confirmation_id,
                    "order_preview": response.order_preview,
                    "order_placed": response.order_placed,
                    "requires_confirmation": response.requires_confirmation,
                    "requires_high_value_reconfirmation": response.requires_high_value_reconfirmation,
                    "warnings": response.warnings,
                }
                db.add(
                    ConversationMessage(
                        conversation_id=conv.id,
                        role="assistant",
                        content=response.reply,
                        input_mode="text",
                        metadata_json=meta,
                        created_at=now,
                    )
                )
                db.add(conv)
                db.commit()

    return response.model_copy(update={"conversation_id": conv_id})
