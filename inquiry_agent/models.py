from __future__ import annotations

from enum import StrEnum
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StrictBool, StringConstraints

InquiryId = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        pattern=r"^inq_\d{14}_[0-9a-f]{8}$",
    ),
]
NonBlankStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class StructuredModel(BaseModel):
    model_config = ConfigDict(validate_assignment=True)


class Category(StrEnum):
    REPAIR_REQUEST = "修理依頼"
    PURCHASE_REQUEST = "購入依頼"
    DEFECT_OR_COMPLAINT = "不具合・クレーム"
    GENERAL_QUESTION = "一般質問"
    DOCUMENT_REQUEST = "資料請求"
    EC_NOTIFICATION = "EC関連通知"
    EC_URGENT_REQUEST = "ECサイトからの緊急対応依頼"
    PARTNER_CONTACT = "関係会社からの連絡"
    SALES_EMAIL = "営業メール"
    SPAM = "迷惑メール"
    NEWSLETTER = "ニュースレター"
    OTHER = "その他"


class Urgency(StrEnum):
    HIGH = "高"
    MEDIUM = "中"
    LOW = "低"


class Status(StrEnum):
    NO_ACTION_REQUIRED = "対応不要"
    NEEDS_REVIEW = "要確認"
    OPEN = "未対応"


class TriageDecision(StructuredModel):
    category: Category
    urgency: Urgency
    status: Status
    summary: NonBlankStr
    recommended_action: NonBlankStr
    requires_reply: StrictBool
    requires_ticket: StrictBool
    reason: NonBlankStr


class ReplyDraft(StructuredModel):
    reply_draft: NonBlankStr


class InquiryResult(StructuredModel):
    inquiry_id: InquiryId
    email_body: str
    category: Category | None = None
    urgency: Urgency | None = None
    status: Status | None = None
    summary: NonBlankStr | None = None
    recommended_action: NonBlankStr | None = None
    requires_reply: StrictBool | None = None
    requires_ticket: StrictBool | None = None
    reason: NonBlankStr | None = None
    reply_draft: NonBlankStr | None = None
    reply_agent_called: StrictBool = False
    ticket_saved: StrictBool = False
    ticket_path: Path | None = None
    processing_error: str | None = None
    created_at: NonBlankStr

    @classmethod
    def from_error(
        cls,
        *,
        inquiry_id: str,
        email_body: str,
        processing_error: str,
        created_at: str,
    ) -> InquiryResult:
        return cls(
            inquiry_id=inquiry_id,
            email_body=email_body,
            processing_error=processing_error,
            created_at=created_at,
        )


class TicketRecord(StructuredModel):
    inquiry_id: InquiryId
    email_body: str
    category: Category | None = None
    urgency: Urgency | None = None
    status: Status | None = None
    summary: NonBlankStr | None = None
    recommended_action: NonBlankStr | None = None
    reply_draft: NonBlankStr | None = None
    processing_error: str | None = None
    created_at: NonBlankStr


class LogRecord(StructuredModel):
    inquiry_id: InquiryId
    email_body: str
    category: Category | None = None
    urgency: Urgency | None = None
    status: Status | None = None
    summary: NonBlankStr | None = None
    recommended_action: NonBlankStr | None = None
    requires_reply: StrictBool | None = None
    requires_ticket: StrictBool | None = None
    reason: NonBlankStr | None = None
    reply_draft: NonBlankStr | None = None
    reply_agent_called: StrictBool
    ticket_saved: StrictBool
    ticket_path: str | None = None
    processing_error: str | None = None
    created_at: NonBlankStr


class CliOutput(StructuredModel):
    inquiry_id: InquiryId
    category: Category | None = None
    urgency: Urgency | None = None
    status: Status | None = None
    summary: NonBlankStr | None = None
    recommended_action: NonBlankStr | None = None
    reply_draft: NonBlankStr | None = None
    ticket_saved: StrictBool
    ticket_path: str | None = None
    processing_error: str | None = None


CLI_OUTPUT_FIELDS = (
    "inquiry_id",
    "category",
    "urgency",
    "status",
    "summary",
    "recommended_action",
    "reply_draft",
    "ticket_saved",
    "ticket_path",
    "processing_error",
)


def cli_output_from_result(result: InquiryResult) -> CliOutput:
    return CliOutput(
        inquiry_id=result.inquiry_id,
        category=result.category,
        urgency=result.urgency,
        status=result.status,
        summary=result.summary,
        recommended_action=result.recommended_action,
        reply_draft=result.reply_draft,
        ticket_saved=result.ticket_saved,
        ticket_path=str(result.ticket_path) if result.ticket_path is not None else None,
        processing_error=result.processing_error,
    )
