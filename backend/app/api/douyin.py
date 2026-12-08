"""Official Douyin enterprise DM webhook and durable reply queue."""
import asyncio
from contextlib import closing
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Request, Response
import httpx

from app.api.auth import require_admin
from app.services.support import answer_customer

router = APIRouter(prefix="/api/v1/channels/douyin", tags=["douyin"])
logger = logging.getLogger(__name__)
CLIENT_KEY = os.getenv("DOUYIN_CLIENT_KEY", "").strip()
CLIENT_SECRET = os.getenv("DOUYIN_CLIENT_SECRET", "").strip()
ACCOUNT_ID = os.getenv("DOUYIN_OPEN_ID", "").strip()
ACCESS_TOKEN = os.getenv("DOUYIN_ACCESS_TOKEN", "").strip()
REPLY_MODE = os.getenv("DOUYIN_REPLY_MODE", "preview").strip()
QUEUE_PATH = Path(os.getenv("DOUYIN_QUEUE_PATH", "data/douyin.sqlite"))
SEND_URL = "https://open.douyin.com/enterprise/im/message/send/"
MAX_BODY = 64 * 1024


def configured():
    return bool(CLIENT_KEY and CLIENT_SECRET and ACCOUNT_ID and (
        REPLY_MODE == "preview" or (REPLY_MODE == "live" and ACCESS_TOKEN)
    ))


def connect():
    conn = sqlite3.connect(QUEUE_PATH, timeout=2)
    conn.row_factory = sqlite3.Row
    return conn


def prepare_queue():
    QUEUE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect()) as conn, conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS douyin_messages (
                id INTEGER PRIMARY KEY,
                key TEXT NOT NULL UNIQUE,
                account TEXT NOT NULL,
                sender TEXT NOT NULL,
                question TEXT NOT NULL,
                mode TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                reply TEXT,
                handoff INTEGER,
                failure TEXT
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS douyin_queue ON douyin_messages(account, status, id)")
        conn.execute("CREATE INDEX IF NOT EXISTS douyin_history ON douyin_messages(account, sender, mode, id)")


def enqueue(message_id, sender, question):
    key = hashlib.sha256(f"{CLIENT_KEY}:{message_id}".encode()).hexdigest()
    with closing(connect()) as conn, conn:
        conn.execute(
            """INSERT INTO douyin_messages(key, account, sender, question, mode)
               VALUES (?, ?, ?, ?, ?) ON CONFLICT(key) DO NOTHING""",
            (key, ACCOUNT_ID, sender, question, REPLY_MODE),
        )


@router.post("/webhook")
async def webhook(request: Request):
    if not configured():
        raise HTTPException(503, "Douyin channel is disabled")

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY:
            raise HTTPException(413, "Event is too large")
        body.extend(chunk)

    signature = request.headers.get("X-Douyin-Signature", "")
    expected = hashlib.sha1(CLIENT_SECRET.encode() + body).hexdigest()
    signed = hmac.compare_digest(signature.lower().encode(), expected.encode())
    try:
        event = json.loads(body)
    except (ValueError, UnicodeError):
        raise HTTPException(400, "Invalid event JSON")
    if not isinstance(event, dict):
        raise HTTPException(400, "Invalid event")
    if event.get("client_key") != CLIENT_KEY:
        raise HTTPException(403, "Unexpected client key")

    content = event.get("content")
    if event.get("event") == "verify_webhook":
        if signature and not signed:
            raise HTTPException(403, "Invalid signature")
        challenge = content.get("challenge") if isinstance(content, dict) else None
        if type(challenge) not in (int, str):
            raise HTTPException(400, "Invalid challenge")
        return Response(json.dumps({"challenge": challenge}), media_type="text/plain")

    if not signed:
        raise HTTPException(403, "Invalid signature")
    if event.get("event") != "receive_msg" or event.get("to_user_id") != ACCOUNT_ID:
        return {"ok": True}
    sender = event.get("from_user_id")
    question = content.get("text") if isinstance(content, dict) and content.get("message_type") == "text" else None
    if not isinstance(question, str) or not question.strip() or sender == ACCOUNT_ID:
        return {"ok": True}

    message_id = request.headers.get("Msg-Id", "").strip()
    if not message_id or len(message_id) > 256 or not isinstance(sender, str) or not 0 < len(sender) <= 512:
        raise HTTPException(400, "Missing or invalid message identifiers")
    try:
        await asyncio.to_thread(enqueue, message_id, sender, question.strip()[:2000])
    except sqlite3.Error:
        logger.exception("Douyin webhook could not enqueue event")
        raise HTTPException(503, "Queue unavailable")
    return {"ok": True}


@router.get("/messages", dependencies=[Depends(require_admin)])
def recent_messages():
    if not configured():
        return {"enabled": False, "messages": []}
    with closing(connect()) as conn:
        rows = conn.execute("""
            SELECT id, sender, question, mode, status, received_at, reply, handoff, failure
            FROM douyin_messages WHERE account = ? ORDER BY id DESC LIMIT 50
        """, (ACCOUNT_ID,)).fetchall()
    return {"enabled": True, "mode": REPLY_MODE, "messages": [dict(row) for row in rows]}


def next_message():
    with closing(connect()) as conn, conn:
        conn.execute("""
            UPDATE douyin_messages SET status = 'expired'
            WHERE account = ? AND status = 'queued' AND received_at < datetime('now', '-1 day')
        """, (ACCOUNT_ID,))
        row = conn.execute("""
            SELECT * FROM douyin_messages WHERE account = ? AND status = 'queued' ORDER BY id LIMIT 1
        """, (ACCOUNT_ID,)).fetchone()
        if row is None:
            return None, []
        previous = conn.execute("""
            SELECT question, reply FROM douyin_messages
            WHERE account = ? AND sender = ? AND mode = ? AND id < ?
              AND status = ? AND received_at >= datetime('now', '-1 day')
            ORDER BY id DESC LIMIT 3
        """, (ACCOUNT_ID, row["sender"], row["mode"], row["id"],
              "sent" if row["mode"] == REPLY_MODE == "live" else "preview")).fetchall()
    history = []
    for item in reversed(previous):
        history.extend([
            {"role": "user", "content": item["question"]},
            {"role": "assistant", "content": item["reply"]},
        ])
    return row, history


def update_message(message_id, status, expected_status, reply=None, handoff=None, failure=None):
    with closing(connect()) as conn, conn:
        cursor = conn.execute("""
            UPDATE douyin_messages SET status = ?, reply = COALESCE(?, reply),
            handoff = COALESCE(?, handoff), failure = ? WHERE id = ? AND status = ?
        """, (status, reply, handoff, failure, message_id, expected_status))
    return cursor.rowcount == 1


async def send_text(client, recipient, reply):
    response = await client.post(
        SEND_URL, params={"open_id": ACCOUNT_ID}, headers={"access-token": ACCESS_TOKEN},
        json={
            "to_user_id": recipient,
            "message_type": "text",
            "content": json.dumps({"text": reply}, ensure_ascii=False),
        },
    )
    response.raise_for_status()
    result = response.json()
    code = result.get("data", {}).get("error_code")
    extra_code = (result.get("extra") or {}).get("error_code", 0)
    if str(code) == "0":
        code = extra_code
    if str(code) != "0":
        return f"douyin_error_{code}" if str(code).isdecimal() else "unexpected_response"
    return None


async def process_next(client):
    row, history = await asyncio.to_thread(next_message)
    if row is None:
        return False
    reply, _, handoff = await answer_customer(row["question"], history, plain_text=True)
    reply = reply[:200]
    live = row["mode"] == REPLY_MODE == "live"
    status = "sending" if live else "preview"
    claimed = await asyncio.to_thread(update_message, row["id"], status, "queued", reply, handoff)
    if live and claimed:
        try:
            failure = await send_text(client, row["sender"], reply)
        except (httpx.HTTPError, ValueError, AttributeError) as exc:
            failure = type(exc).__name__
        # A transport timeout may mean Douyin already accepted it. Keep the record for review.
        await asyncio.to_thread(update_message, row["id"], "failed" if failure else "sent", "sending", failure=failure)
        if failure:
            logger.warning("Douyin reply %s requires review: %s", row["id"], failure)
    return True


async def run_worker():
    # ponytail: one worker per deployment preserves reply ordering with the local SQLite queue.
    async with httpx.AsyncClient(timeout=10) as client:
        while True:
            try:
                if await process_next(client):
                    continue
            except Exception:
                logger.exception("Douyin reply worker error")
            await asyncio.sleep(1)
