from __future__ import annotations

import json
from pathlib import Path

from inquiry_agent.models import Category, InquiryResult, Status, Urgency
from inquiry_agent.storage import Storage

EXPECTED_LOG_FIELDS = {
    "inquiry_id",
    "email_body",
    "category",
    "urgency",
    "status",
    "summary",
    "recommended_action",
    "requires_reply",
    "requires_ticket",
    "reason",
    "reply_draft",
    "reply_agent_called",
    "ticket_saved",
    "ticket_path",
    "processing_error",
    "created_at",
}


def make_result() -> InquiryResult:
    return InquiryResult(
        inquiry_id="inq_20260501120000_12345678",
        email_body="修理をお願いしたいです。",
        category=Category.REPAIR_REQUEST,
        urgency=Urgency.HIGH,
        status=Status.OPEN,
        summary="修理依頼",
        recommended_action="担当者が確認する。",
        requires_reply=True,
        requires_ticket=True,
        reason="修理依頼のため。",
        reply_draft="確認してご連絡します。",
        reply_agent_called=True,
        ticket_saved=False,
        created_at="2026-05-01T12:00:00+09:00",
    )


def test_save_ticket_writes_readable_json(tmp_path: Path) -> None:
    storage = Storage(tickets_dir=tmp_path / "tickets", logs_dir=tmp_path / "logs")
    result = make_result()

    path = storage.save_ticket(result)

    text = path.read_text(encoding="utf-8")
    assert "\n  " in text
    data = json.loads(text)
    assert data["category"] == "修理依頼"
    assert data["email_body"] == "修理をお願いしたいです。"


def test_append_log_writes_json_line(tmp_path: Path) -> None:
    storage = Storage(tickets_dir=tmp_path / "tickets", logs_dir=tmp_path / "logs")
    result = make_result()
    result.ticket_path = tmp_path / "tickets" / f"{result.inquiry_id}.json"
    result.ticket_saved = True

    path = storage.append_log(result)

    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    data = json.loads(lines[0])
    assert data["reply_agent_called"] is True
    assert data["ticket_saved"] is True
    assert data["ticket_path"] == str(result.ticket_path)


def test_append_log_includes_all_required_fields(tmp_path: Path) -> None:
    storage = Storage(tickets_dir=tmp_path / "tickets", logs_dir=tmp_path / "logs")
    result = make_result()

    path = storage.append_log(result)

    data = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert set(data) == EXPECTED_LOG_FIELDS
    assert data["email_body"] == "修理をお願いしたいです。"
    assert data["category"] == "修理依頼"
    assert data["urgency"] == "高"
    assert data["status"] == "未対応"
    assert data["requires_reply"] is True
    assert data["requires_ticket"] is True
    assert data["reason"] == "修理依頼のため。"
    assert data["processing_error"] is None


def test_append_log_appends_multiple_results_to_same_jsonl_file(tmp_path: Path) -> None:
    storage = Storage(tickets_dir=tmp_path / "tickets", logs_dir=tmp_path / "logs")
    first = make_result()
    second = make_result()
    second.inquiry_id = "inq_20260501120001_87654321"
    second.email_body = "営業資料をお送りします。"
    second.category = Category.SALES_EMAIL
    second.urgency = Urgency.LOW
    second.status = Status.NO_ACTION_REQUIRED
    second.summary = "営業資料の案内"
    second.recommended_action = "対応不要として記録する。"
    second.requires_reply = False
    second.requires_ticket = False
    second.reason = "明らかな営業メールのため。"
    second.reply_draft = None
    second.reply_agent_called = False

    first_path = storage.append_log(first)
    second_path = storage.append_log(second)

    assert first_path == second_path
    records = [
        json.loads(line)
        for line in second_path.read_text(encoding="utf-8").splitlines()
    ]
    assert [record["inquiry_id"] for record in records] == [
        "inq_20260501120000_12345678",
        "inq_20260501120001_87654321",
    ]
    assert records[0]["requires_reply"] is True
    assert records[1]["requires_reply"] is False


def test_append_log_keeps_multiline_body_in_single_json_line(tmp_path: Path) -> None:
    storage = Storage(tickets_dir=tmp_path / "tickets", logs_dir=tmp_path / "logs")
    result = make_result()
    result.email_body = "1行目\n2行目\n3行目"

    path = storage.append_log(result)

    raw_text = path.read_text(encoding="utf-8")
    lines = raw_text.splitlines()
    assert len(lines) == 1
    assert "\\n" in lines[0]
    assert json.loads(lines[0])["email_body"] == "1行目\n2行目\n3行目"
