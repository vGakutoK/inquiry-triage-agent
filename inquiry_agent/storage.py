from __future__ import annotations

import json
from pathlib import Path

from inquiry_agent.models import InquiryResult, LogRecord, TicketRecord


class Storage:
    def __init__(
        self,
        *,
        tickets_dir: Path | str = "tickets",
        logs_dir: Path | str = "logs",
    ) -> None:
        self.tickets_dir = Path(tickets_dir)
        self.logs_dir = Path(logs_dir)

    def save_ticket(self, result: InquiryResult) -> Path:
        self.tickets_dir.mkdir(parents=True, exist_ok=True)
        path = self.tickets_dir / f"{result.inquiry_id}.json"
        record = TicketRecord(
            inquiry_id=result.inquiry_id,
            email_body=result.email_body,
            category=result.category,
            urgency=result.urgency,
            status=result.status,
            summary=result.summary,
            recommended_action=result.recommended_action,
            reply_draft=result.reply_draft,
            processing_error=result.processing_error,
            created_at=result.created_at,
        )
        path.write_text(
            record.model_dump_json(indent=2),
            encoding="utf-8",
        )
        return path

    def append_log(self, result: InquiryResult) -> Path:
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        path = self.logs_dir / "agent_log.jsonl"
        record = LogRecord(
            inquiry_id=result.inquiry_id,
            email_body=result.email_body,
            category=result.category,
            urgency=result.urgency,
            status=result.status,
            summary=result.summary,
            recommended_action=result.recommended_action,
            requires_reply=result.requires_reply,
            requires_ticket=result.requires_ticket,
            reason=result.reason,
            reply_draft=result.reply_draft,
            reply_agent_called=result.reply_agent_called,
            ticket_saved=result.ticket_saved,
            ticket_path=str(result.ticket_path) if result.ticket_path is not None else None,
            processing_error=result.processing_error,
            created_at=result.created_at,
        )
        with path.open("a", encoding="utf-8") as log_file:
            log_file.write(json.dumps(record.model_dump(mode="json"), ensure_ascii=False))
            log_file.write("\n")
        return path
