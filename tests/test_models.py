from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from inquiry_agent.models import (
    Category,
    CliOutput,
    InquiryResult,
    LogRecord,
    ReplyDraft,
    Status,
    TicketRecord,
    TriageDecision,
    Urgency,
    cli_output_from_result,
)

VALID_INQUIRY_ID = "inq_20260501120000_1234abcd"
CREATED_AT = "2026-05-01T12:00:00+09:00"


def make_decision(**overrides: object) -> TriageDecision:
    data: dict[str, object] = {
        "category": Category.REPAIR_REQUEST,
        "urgency": Urgency.HIGH,
        "status": Status.OPEN,
        "summary": "製品修理の相談",
        "recommended_action": "担当者が修理受付に必要な情報を確認する。",
        "requires_reply": True,
        "requires_ticket": True,
        "reason": "顧客から修理依頼があり、返信と後続対応が必要。",
    }
    data.update(overrides)
    return TriageDecision(**data)


def make_result(**overrides: object) -> InquiryResult:
    data: dict[str, object] = {
        "inquiry_id": VALID_INQUIRY_ID,
        "email_body": "修理をお願いしたいです。",
        "category": Category.REPAIR_REQUEST,
        "urgency": Urgency.HIGH,
        "status": Status.OPEN,
        "summary": "製品修理の相談",
        "recommended_action": "担当者が確認する。",
        "requires_reply": True,
        "requires_ticket": True,
        "reason": "修理依頼のため。",
        "reply_draft": "確認してご連絡します。",
        "reply_agent_called": True,
        "ticket_saved": True,
        "ticket_path": Path("tickets") / f"{VALID_INQUIRY_ID}.json",
        "created_at": CREATED_AT,
    }
    data.update(overrides)
    return InquiryResult(**data)


def test_triage_decision_accepts_all_enum_values() -> None:
    for category in Category:
        decision = make_decision(category=category)
        assert decision.category is category

    for urgency in Urgency:
        decision = make_decision(urgency=urgency)
        assert decision.urgency is urgency

    for status in Status:
        decision = make_decision(status=status)
        assert decision.status is status


def test_triage_decision_keeps_enums_in_python_and_serializes_values_to_json() -> None:
    decision = make_decision(category="修理依頼", urgency="高", status="未対応")

    assert decision.category is Category.REPAIR_REQUEST
    assert decision.urgency is Urgency.HIGH
    assert decision.status is Status.OPEN
    assert decision.model_dump()["category"] is Category.REPAIR_REQUEST
    assert decision.model_dump(mode="json")["category"] == "修理依頼"
    assert decision.model_dump_json()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("category", "未定義"),
        ("urgency", "最高"),
        ("status", "対応済"),
    ],
)
def test_triage_decision_rejects_invalid_enum_values(field: str, value: str) -> None:
    with pytest.raises(ValidationError):
        make_decision(**{field: value})


@pytest.mark.parametrize("field", ["summary", "recommended_action", "reason"])
@pytest.mark.parametrize("value", ["", "   "])
def test_triage_decision_rejects_blank_required_text(field: str, value: str) -> None:
    with pytest.raises(ValidationError):
        make_decision(**{field: value})


def test_required_text_is_trimmed_and_kept_when_non_blank() -> None:
    decision = make_decision(summary="  修理相談  ")

    assert decision.summary == "修理相談"


@pytest.mark.parametrize("field", ["requires_reply", "requires_ticket"])
def test_triage_decision_rejects_non_bool_control_flags(field: str) -> None:
    with pytest.raises(ValidationError):
        make_decision(**{field: "true"})


def test_reply_draft_rejects_blank_text() -> None:
    with pytest.raises(ValidationError):
        ReplyDraft(reply_draft="   ")


def test_reply_draft_accepts_minimum_non_blank_text() -> None:
    reply = ReplyDraft(reply_draft="可")

    assert reply.reply_draft == "可"


@pytest.mark.parametrize(
    "inquiry_id",
    [
        "inq_20260501120000_1234abcd",
        " inq_20260501120000_deadbeef ",
    ],
)
def test_inquiry_id_accepts_valid_format(inquiry_id: str) -> None:
    result = make_result(inquiry_id=inquiry_id)

    assert result.inquiry_id.startswith("inq_20260501120000_")
    assert len(result.inquiry_id.rsplit("_", maxsplit=1)[1]) == 8


@pytest.mark.parametrize(
    "inquiry_id",
    [
        "inq_20260501120000_1234abc",
        "inq_20260501120000_1234abcde",
        "inq_20260501120000_1234abcg",
        "inq_2026050112000_1234abcd",
        "inq_202605011200_1234abcd",
        "inq_202605011200000_1234abcd",
        "bad_20260501120000_1234abcd",
    ],
)
def test_inquiry_id_rejects_invalid_format(inquiry_id: str) -> None:
    with pytest.raises(ValidationError):
        make_result(inquiry_id=inquiry_id)


def test_inquiry_result_validates_assignment() -> None:
    result = make_result()

    with pytest.raises(ValidationError):
        result.ticket_saved = "true"  # type: ignore[assignment]

    with pytest.raises(ValidationError):
        result.status = "対応済"  # type: ignore[assignment]


def test_storage_and_output_models_accept_optional_none_fields() -> None:
    result = InquiryResult(
        inquiry_id=VALID_INQUIRY_ID,
        email_body="営業メール",
        ticket_saved=False,
        created_at=CREATED_AT,
    )

    ticket = TicketRecord(
        inquiry_id=result.inquiry_id,
        email_body=result.email_body,
        created_at=result.created_at,
    )
    log = LogRecord(
        inquiry_id=result.inquiry_id,
        email_body=result.email_body,
        reply_agent_called=False,
        ticket_saved=False,
        created_at=result.created_at,
    )
    output = CliOutput(
        inquiry_id=result.inquiry_id,
        ticket_saved=False,
    )

    assert ticket.category is None
    assert log.requires_reply is None
    assert output.summary is None


def test_cli_output_from_result_converts_path_and_serializes_enum_values() -> None:
    result = make_result()

    output = cli_output_from_result(result)
    data = output.model_dump(mode="json")

    assert output.category is Category.REPAIR_REQUEST
    assert data["category"] == "修理依頼"
    assert data["ticket_path"] == f"tickets/{VALID_INQUIRY_ID}.json"
