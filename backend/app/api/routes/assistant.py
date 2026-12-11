"""Shopping assistant endpoint (answers only from the app's own data, see app/assistant/)."""
from dataclasses import asdict

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.assistant.agent import answer
from app.core.config import settings
from app.database.connection import get_db
from app.schemas.assistant import ChatIn, ChatOut

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


@router.get("/status")
def status():
    return {"mode": "llm" if settings.anthropic_api_key else "offline", "model": settings.assistant_model if settings.anthropic_api_key else None}


@router.post("/chat", response_model=ChatOut)
def chat(body: ChatIn, db: Session = Depends(get_db)):
    r = answer(db, [m.model_dump() for m in body.messages])
    return ChatOut(**asdict(r))
