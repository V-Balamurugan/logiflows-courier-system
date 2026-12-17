"""Centralized idempotency guard binding authenticated actor, operation scope, key & SHA-256 request digest."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import json
from typing import Any, Dict, Optional

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.reliability import IdempotencyRecord


class IdempotencyService:
    """Enforces safe duplicate request replay while rejecting payload reuse conflicts with 409 Conflict."""

    @staticmethod
    def canonical_hash(payload: Any) -> str:
        raw = json.dumps(payload or {}, sort_keys=True, default=str)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @staticmethod
    def build_lookup_key(actor_user_id: Optional[int], scope: str, idempotency_key: str) -> str:
        return f"{actor_user_id or 0}:{scope}:{idempotency_key.strip()}"

    @classmethod
    def check_existing(
        cls,
        db: Session,
        *,
        actor_user_id: Optional[int],
        scope: str,
        idempotency_key: Optional[str],
        payload: Any,
    ) -> Optional[Dict[str, Any]]:
        if not idempotency_key or not idempotency_key.strip():
            return None
        lookup = cls.build_lookup_key(actor_user_id, scope, idempotency_key)
        existing = db.query(IdempotencyRecord).filter(IdempotencyRecord.lookup_key == lookup).first()
        if not existing:
            return None
        now = datetime.now(timezone.utc)
        if existing.expires_at:
            exp = existing.expires_at.replace(tzinfo=timezone.utc) if existing.expires_at.tzinfo is None else existing.expires_at
            if exp < now:
                db.delete(existing)
                db.flush()
                return None

        req_hash = cls.canonical_hash(payload)
        if existing.request_hash != req_hash:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency key already used with a different request payload.",
            )
        return json.loads(existing.response_body_json)

    @classmethod
    def store_result(
        cls,
        db: Session,
        *,
        actor_user_id: Optional[int],
        scope: str,
        idempotency_key: Optional[str],
        payload: Any,
        response_body: Any,
        response_status: int = 200,
        ttl_hours: int = 24,
        commit: bool = True,
    ) -> None:
        if not idempotency_key or not idempotency_key.strip():
            return
        lookup = cls.build_lookup_key(actor_user_id, scope, idempotency_key)
        req_hash = cls.canonical_hash(payload)
        now = datetime.now(timezone.utc)
        row = IdempotencyRecord(
            lookup_key=lookup,
            actor_user_id=actor_user_id,
            scope=scope,
            idempotency_key=idempotency_key.strip(),
            request_hash=req_hash,
            response_status=response_status,
            response_body_json=json.dumps(response_body, default=str),
            expires_at=now + timedelta(hours=ttl_hours),
            created_at=now,
        )
        try:
            with db.begin_nested():
                db.add(row)
                db.flush()
            if commit:
                db.commit()
        except IntegrityError:
            # Concurrent duplicate writer already persisted; verify payload equality cleanly
            existing = db.query(IdempotencyRecord).filter(IdempotencyRecord.lookup_key == lookup).first()
            if existing and existing.request_hash != req_hash:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Idempotency key already used with a different request payload.",
                )
