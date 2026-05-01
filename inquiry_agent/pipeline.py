from __future__ import annotations

from datetime import datetime
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from inquiry_agent.agents import AgentRunner, OpenAIAgentRunner
from inquiry_agent.models import InquiryResult
from inquiry_agent.storage import Storage

TOKYO = ZoneInfo("Asia/Tokyo")


def current_timestamp() -> str:
    return datetime.now(TOKYO).isoformat(timespec="seconds")


def generate_inquiry_id(now: datetime | None = None) -> str:
    current = now.astimezone(TOKYO) if now is not None and now.tzinfo else now
    timestamp = (current or datetime.now(TOKYO)).strftime("%Y%m%d%H%M%S")
    return f"inq_{timestamp}_{uuid4().hex[:8]}"


def append_processing_error(existing: str | None, new_error: Exception | str) -> str:
    new_text = str(new_error)
    if existing:
        return f"{existing}; {new_text}"
    return new_text


def save_ticket_if_needed(result: InquiryResult, storage: Storage) -> None:
    if result.requires_ticket is not True and result.processing_error is None:
        return

    try:
        result.ticket_path = storage.save_ticket(result)
        result.ticket_saved = True
    except Exception as exc:  # noqa: BLE001
        result.ticket_path = None
        result.ticket_saved = False
        result.processing_error = append_processing_error(result.processing_error, exc)


async def process_inquiry(
    email_body: str,
    *,
    runner: AgentRunner | None = None,
    storage: Storage | None = None,
    inquiry_id: str | None = None,
) -> InquiryResult:
    runner = runner or OpenAIAgentRunner()
    storage = storage or Storage()
    result = InquiryResult(
        inquiry_id=inquiry_id or generate_inquiry_id(),
        email_body=email_body,
        created_at=current_timestamp(),
    )

    try:
        decision = await runner.triage(email_body)
        result.category = decision.category
        result.urgency = decision.urgency
        result.status = decision.status
        result.summary = decision.summary
        result.recommended_action = decision.recommended_action
        result.requires_reply = decision.requires_reply
        result.requires_ticket = decision.requires_ticket
        result.reason = decision.reason

        if decision.requires_reply:
            result.reply_agent_called = True
            try:
                result.reply_draft = await runner.draft_reply(email_body, decision)
            except Exception as exc:  # noqa: BLE001
                result.processing_error = append_processing_error(result.processing_error, exc)

        save_ticket_if_needed(result, storage)

    except Exception as exc:  # noqa: BLE001
        result.processing_error = append_processing_error(result.processing_error, exc)
        save_ticket_if_needed(result, storage)

    try:
        storage.append_log(result)
    except Exception as exc:  # noqa: BLE001
        result.processing_error = append_processing_error(result.processing_error, exc)
        save_ticket_if_needed(result, storage)

    return result


def read_email_body_from_file(path: Path) -> str:
    return path.read_text(encoding="utf-8")
