"""
Pseudogram API Simulator

A lightweight FastAPI app that simulates the Pseudogram DM API for local
development and integration testing. It mimics:
  - POST /v1/dm     -> Send a DM (returns 202 with dm_id)
  - GET  /v1/dm/:id -> Check DM delivery status

Configurable behavior via query params or headers for testing edge cases:
  - ?fail=400  -> Return 400 Bad Request
  - ?fail=429  -> Return 429 Too Many Requests
  - ?fail=500  -> Return 500 Internal Server Error
  - ?status=failed -> Return 'failed' status on GET
"""
import uuid
from datetime import datetime, timezone
from typing import Optional
from fastapi import FastAPI, Request, HTTPException
from pydantic import BaseModel

simulator_app = FastAPI(title="Pseudogram API Simulator", version="1.0.0")

# In-memory store for sent DMs
_dm_store: dict[str, dict] = {}


class SendDmRequest(BaseModel):
    user_id: str
    message: str


class SendDmResponse(BaseModel):
    dm_id: str
    status: str = "queued"


class DmStatusResponse(BaseModel):
    dm_id: str
    status: str
    delivered_at: Optional[str] = None


@simulator_app.post("/v1/dm", status_code=202)
async def send_dm(request: Request, payload: SendDmRequest) -> SendDmResponse:
    """Simulate sending a DM."""
    # Allow forcing error responses via query params (for testing)
    fail_code = request.query_params.get("fail")
    if fail_code:
        code = int(fail_code)
        raise HTTPException(status_code=code, detail=f"Simulated {code} error")

    dm_id = str(uuid.uuid4())
    idempotency_key = request.headers.get("Idempotency-Key", "")

    _dm_store[dm_id] = {
        "dm_id": dm_id,
        "user_id": payload.user_id,
        "message": payload.message,
        "status": "delivered",  # Auto-deliver in simulator
        "idempotency_key": idempotency_key,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }

    return SendDmResponse(dm_id=dm_id, status="queued")


@simulator_app.get("/v1/dm/{dm_id}")
async def get_dm_status(dm_id: str, request: Request) -> DmStatusResponse:
    """Check DM delivery status."""
    # Allow forcing specific status via query param
    force_status = request.query_params.get("status")

    dm = _dm_store.get(dm_id)
    if not dm:
        raise HTTPException(status_code=404, detail="DM not found")

    status = force_status or dm.get("status", "delivered")

    return DmStatusResponse(
        dm_id=dm_id,
        status=status,
        delivered_at=dm.get("created_at") if status == "delivered" else None,
    )


@simulator_app.delete("/v1/dm", status_code=204)
async def clear_all_dms() -> None:
    """Test helper: clear all stored DMs."""
    _dm_store.clear()


@simulator_app.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": "pseudogram-simulator"}
