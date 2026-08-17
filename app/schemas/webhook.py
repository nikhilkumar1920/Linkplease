"""
Webhook payload schema.

Supports two wire formats:

1. Real Pseudogram API (nested):
   {
     "event_id": "evt_01J8ZQ4K2N7RXA",
     "event_type": "comment.created",
     "sent_at": "...",
     "data": {
       "comment_id": "cmt_9f2a7c",
       "post_id": "post_44de1b",
       "text": "PRICE please",
       "created_at": "...",
       "from": { "user_id": "usr_3b91fe", "username": "arjun.shoots" }
     }
   }

2. Flat test/legacy format:
   {
     "event_id": "...",
     "event_type": "comment.created",
     "comment_text": "...",
     "user_id": "...",
     "post_id": "..."
   }

`WebhookPayload.from_raw(dict)` accepts either shape and normalises to
the same internal representation so the rest of the code is format-agnostic.
"""
import uuid
from typing import Optional
from pydantic import BaseModel, Field, field_validator


# ── Internal normalised representation ────────────────────────────────────

class WebhookPayload(BaseModel):
    """
    Normalised webhook event — format-independent after `from_raw()`.

    Always populated:
      event_id, event_type

    Populated for comment.created:
      user_id, comment_text, post_id, comment_id

    Populated for comment.deleted:
      comment_id  (user_id / text may be absent per spec)
    """
    event_id: str
    event_type: str
    user_id: Optional[str] = None
    comment_text: Optional[str] = None
    post_id: Optional[str] = None
    comment_id: Optional[str] = None  # cmt_xxx from data.comment_id
    instagram_business_id: Optional[str] = None

    @classmethod
    def from_raw(cls, data: dict) -> "WebhookPayload":
        """
        Parse either the real nested Pseudogram payload or the flat test payload.
        Raises ValueError / KeyError on bad input (caught by route and → 422).
        """
        event_id = data.get("event_id", "").strip()
        if not event_id:
            raise ValueError("event_id is required")

        event_type = data.get("event_type", "").strip()
        if not event_type:
            raise ValueError("event_type is required")

        # ── Meta / Instagram Webhook format ──────────────────────────────────────────
        if data.get("object") == "instagram":
            entries = data.get("entry", [])
            if entries:
                entry = entries[0]
                changes = entry.get("changes", [])
                if changes:
                    change = changes[0]
                    value = change.get("value", {})
                    from_user = value.get("from", {})
                    comment_id = value.get("id")
                    text = value.get("text")
                    post_id = value.get("post", {}).get("id")
                    
                    return cls(
                        event_id=comment_id or str(uuid.uuid4()),
                        event_type=f"comment.{change.get('field', 'created')}",
                        user_id=from_user.get("id"),
                        comment_text=text,
                        post_id=post_id,
                        comment_id=comment_id,
                        instagram_business_id=entry.get("id"),
                    )

        # ── Real nested format ─────────────────────────────────────────────
        if "data" in data:
            inner = data["data"]
            from_user = inner.get("from") or {}
            return cls(
                event_id=event_id,
                event_type=event_type,
                user_id=from_user.get("user_id"),
                comment_text=inner.get("text"),
                post_id=inner.get("post_id"),
                comment_id=inner.get("comment_id"),
            )

        # ── Flat test/legacy format ────────────────────────────────────────
        return cls(
            event_id=event_id,
            event_type=event_type,
            user_id=data.get("user_id"),
            comment_text=data.get("comment_text"),
            post_id=data.get("post_id"),
            # Generate a deterministic comment_id from event_id when not provided
            comment_id=data.get("comment_id") or f"cmt_{event_id}",
        )

    def model_dump(self, **kwargs):  # keep existing callers working
        return super().model_dump(**kwargs)


class WebhookResponse(BaseModel):
    status: str = "accepted"
    event_id: str
