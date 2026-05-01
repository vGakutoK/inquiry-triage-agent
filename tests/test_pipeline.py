from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from inquiry_agent.models import Category, InquiryResult, Status, TriageDecision, Urgency
from inquiry_agent.pipeline import generate_inquiry_id, process_inquiry
from inquiry_agent.storage import Storage


class FakeUuid:
    def __init__(self, hex_value: str) -> None:
        self.hex = hex_value


class FakeRunner:
    def __init__(
        self,
        *,
        decision: TriageDecision | None = None,
        reply_draft: str = "お問い合わせありがとうございます。確認のうえご連絡します。",
        triage_error: Exception | None = None,
        reply_error: Exception | None = None,
    ) -> None:
        self.decision = decision or TriageDecision(
            category=Category.REPAIR_REQUEST,
            urgency=Urgency.HIGH,
            status=Status.OPEN,
            summary="製品修理の相談",
            recommended_action="担当者が修理受付に必要な情報を確認する。",
            requires_reply=True,
            requires_ticket=True,
            reason="顧客から修理依頼があり、返信と後続対応が必要。",
        )
        self.reply_draft = reply_draft
        self.triage_error = triage_error
        self.reply_error = reply_error
        self.triage_calls = 0
        self.reply_calls = 0

    async def triage(self, email_body: str) -> TriageDecision:
        self.triage_calls += 1
        if self.triage_error is not None:
            raise self.triage_error
        return self.decision

    async def draft_reply(self, email_body: str, decision: TriageDecision) -> str:
        self.reply_calls += 1
        if self.reply_error is not None:
            raise self.reply_error
        return self.reply_draft


class TicketFailingStorage(Storage):
    def save_ticket(self, result: InquiryResult) -> Path:
        raise OSError("ticket failed")


class LogFailingStorage(Storage):
    def append_log(self, result: InquiryResult) -> Path:
        raise OSError("log failed")


class RecordingLogFailingStorage(Storage):
    def __init__(self, *, tickets_dir: Path | str, logs_dir: Path | str) -> None:
        super().__init__(tickets_dir=tickets_dir, logs_dir=logs_dir)
        self.saved_ticket_paths: list[Path] = []

    def save_ticket(self, result: InquiryResult) -> Path:
        path = super().save_ticket(result)
        self.saved_ticket_paths.append(path)
        return path

    def append_log(self, result: InquiryResult) -> Path:
        raise OSError("log failed")


class TicketAndLogFailingStorage(TicketFailingStorage):
    def append_log(self, result: InquiryResult) -> Path:
        raise OSError("log failed")


def test_generate_inquiry_id_format() -> None:
    inquiry_id = generate_inquiry_id()

    prefix, timestamp, suffix = inquiry_id.split("_")
    assert prefix == "inq"
    assert len(timestamp) == 14
    assert len(suffix) == 8


def test_generate_inquiry_id_uses_tokyo_timestamp_for_aware_datetime(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "inquiry_agent.pipeline.uuid4",
        lambda: FakeUuid("abcdef1234567890"),
    )
    now = datetime(2026, 5, 1, 3, 4, 5, tzinfo=UTC)

    inquiry_id = generate_inquiry_id(now)

    assert inquiry_id == "inq_20260501120405_abcdef12"


def test_generate_inquiry_id_uses_uuid_suffix_for_same_second(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    uuids = iter(
        [
            FakeUuid("1111111122222222"),
            FakeUuid("2222222233333333"),
        ]
    )
    monkeypatch.setattr("inquiry_agent.pipeline.uuid4", lambda: next(uuids))
    now = datetime(2026, 5, 1, 12, 0, 0)

    first = generate_inquiry_id(now)
    second = generate_inquiry_id(now)

    assert first == "inq_20260501120000_11111111"
    assert second == "inq_20260501120000_22222222"
    assert first != second


@pytest.mark.asyncio
async def test_process_inquiry_saves_ticket_and_log(tmp_path: Path) -> None:
    runner = FakeRunner()
    storage = Storage(tickets_dir=tmp_path / "tickets", logs_dir=tmp_path / "logs")

    result = await process_inquiry(
        "修理をお願いしたいです。",
        runner=runner,
        storage=storage,
        inquiry_id="inq_20260501120000_12345678",
    )

    assert result.ticket_saved is True
    assert result.reply_agent_called is True
    assert result.reply_draft == runner.reply_draft
    assert result.processing_error is None
    assert runner.triage_calls == 1
    assert runner.reply_calls == 1

    ticket = json.loads((tmp_path / "tickets" / f"{result.inquiry_id}.json").read_text())
    assert ticket["inquiry_id"] == result.inquiry_id
    assert ticket["category"] == "修理依頼"
    assert "requires_reply" not in ticket

    log_lines = (tmp_path / "logs" / "agent_log.jsonl").read_text().splitlines()
    assert len(log_lines) == 1
    log = json.loads(log_lines[0])
    assert log["requires_reply"] is True
    assert log["requires_ticket"] is True
    assert log["reply_agent_called"] is True


@pytest.mark.asyncio
async def test_process_inquiry_generated_id_matches_result_ticket_and_log(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "inquiry_agent.pipeline.uuid4",
        lambda: FakeUuid("1234abcd99999999"),
    )
    runner = FakeRunner()
    storage = Storage(tickets_dir=tmp_path / "tickets", logs_dir=tmp_path / "logs")

    result = await process_inquiry("修理をお願いしたいです。", runner=runner, storage=storage)

    assert result.inquiry_id.endswith("_1234abcd")
    assert result.ticket_path == tmp_path / "tickets" / f"{result.inquiry_id}.json"

    ticket = json.loads(result.ticket_path.read_text(encoding="utf-8"))
    log = json.loads((tmp_path / "logs" / "agent_log.jsonl").read_text().splitlines()[0])
    assert ticket["inquiry_id"] == result.inquiry_id
    assert log["inquiry_id"] == result.inquiry_id
    assert log["ticket_path"] == str(result.ticket_path)


@pytest.mark.asyncio
async def test_process_inquiry_skips_reply_and_ticket_when_not_required(tmp_path: Path) -> None:
    decision = TriageDecision(
        category=Category.SALES_EMAIL,
        urgency=Urgency.LOW,
        status=Status.NO_ACTION_REQUIRED,
        summary="営業資料の案内",
        recommended_action="対応不要として記録する。",
        requires_reply=False,
        requires_ticket=False,
        reason="明らかな営業メールのため。",
    )
    runner = FakeRunner(decision=decision)
    storage = Storage(tickets_dir=tmp_path / "tickets", logs_dir=tmp_path / "logs")

    result = await process_inquiry("営業資料をお送りします。", runner=runner, storage=storage)

    assert result.ticket_saved is False
    assert result.ticket_path is None
    assert result.reply_draft is None
    assert result.reply_agent_called is False
    assert runner.reply_calls == 0
    assert not (tmp_path / "tickets").exists()

    log = json.loads((tmp_path / "logs" / "agent_log.jsonl").read_text().splitlines()[0])
    assert log["category"] == "営業メール"
    assert log["requires_ticket"] is False


@pytest.mark.asyncio
async def test_process_inquiry_appends_one_log_line_per_inquiry(tmp_path: Path) -> None:
    storage = Storage(tickets_dir=tmp_path / "tickets", logs_dir=tmp_path / "logs")
    repair_runner = FakeRunner()
    sales_runner = FakeRunner(
        decision=TriageDecision(
            category=Category.SALES_EMAIL,
            urgency=Urgency.LOW,
            status=Status.NO_ACTION_REQUIRED,
            summary="営業資料の案内",
            recommended_action="対応不要として記録する。",
            requires_reply=False,
            requires_ticket=False,
            reason="明らかな営業メールのため。",
        )
    )

    first = await process_inquiry(
        "修理をお願いしたいです。",
        runner=repair_runner,
        storage=storage,
        inquiry_id="inq_20260501120000_11111111",
    )
    second = await process_inquiry(
        "営業資料をお送りします。",
        runner=sales_runner,
        storage=storage,
        inquiry_id="inq_20260501120001_22222222",
    )

    log_lines = (tmp_path / "logs" / "agent_log.jsonl").read_text().splitlines()
    logs = [json.loads(line) for line in log_lines]
    assert len(logs) == 2
    assert [log["inquiry_id"] for log in logs] == [first.inquiry_id, second.inquiry_id]
    assert logs[0]["ticket_saved"] is True
    assert logs[1]["ticket_saved"] is False
    assert logs[0]["reason"] == "顧客から修理依頼があり、返信と後続対応が必要。"
    assert logs[1]["reason"] == "明らかな営業メールのため。"


@pytest.mark.asyncio
async def test_process_inquiry_saves_ticket_without_reply_when_only_ticket_required(
    tmp_path: Path,
) -> None:
    decision = TriageDecision(
        category=Category.EC_NOTIFICATION,
        urgency=Urgency.LOW,
        status=Status.NEEDS_REVIEW,
        summary="ECサイトの注文完了通知",
        recommended_action="注文内容を確認し、記録する。",
        requires_reply=False,
        requires_ticket=True,
        reason="返信相手はいないが、記録が必要な通知のため。",
    )
    runner = FakeRunner(decision=decision)
    storage = Storage(tickets_dir=tmp_path / "tickets", logs_dir=tmp_path / "logs")

    result = await process_inquiry("ECサイトで注文が完了しました。", runner=runner, storage=storage)

    assert result.ticket_saved is True
    assert result.ticket_path == tmp_path / "tickets" / f"{result.inquiry_id}.json"
    assert result.reply_agent_called is False
    assert result.reply_draft is None
    assert runner.reply_calls == 0

    ticket = json.loads(result.ticket_path.read_text(encoding="utf-8"))
    assert ticket["category"] == "EC関連通知"
    assert ticket["reply_draft"] is None

    log = json.loads((tmp_path / "logs" / "agent_log.jsonl").read_text().splitlines()[0])
    assert log["requires_reply"] is False
    assert log["requires_ticket"] is True
    assert log["reply_agent_called"] is False


@pytest.mark.asyncio
async def test_process_inquiry_drafts_reply_without_ticket_when_only_reply_required(
    tmp_path: Path,
) -> None:
    decision = TriageDecision(
        category=Category.GENERAL_QUESTION,
        urgency=Urgency.MEDIUM,
        status=Status.NO_ACTION_REQUIRED,
        summary="製品仕様に関する一般質問",
        recommended_action="定型回答を確認して返信する。",
        requires_reply=True,
        requires_ticket=False,
        reason="返信は必要だが、後続対応や記録は不要なため。",
    )
    runner = FakeRunner(decision=decision, reply_draft="仕様をご案内します。")
    storage = Storage(tickets_dir=tmp_path / "tickets", logs_dir=tmp_path / "logs")

    result = await process_inquiry("製品仕様を教えてください。", runner=runner, storage=storage)

    assert result.ticket_saved is False
    assert result.ticket_path is None
    assert result.reply_agent_called is True
    assert result.reply_draft == "仕様をご案内します。"
    assert runner.reply_calls == 1
    assert not (tmp_path / "tickets").exists()

    log = json.loads((tmp_path / "logs" / "agent_log.jsonl").read_text().splitlines()[0])
    assert log["requires_reply"] is True
    assert log["requires_ticket"] is False
    assert log["reply_draft"] == "仕様をご案内します。"


@pytest.mark.asyncio
async def test_triage_error_keeps_inquiry_id_logs_and_confirmation_ticket(tmp_path: Path) -> None:
    runner = FakeRunner(triage_error=RuntimeError("triage failed"))
    storage = Storage(tickets_dir=tmp_path / "tickets", logs_dir=tmp_path / "logs")

    result = await process_inquiry(
        "本文",
        runner=runner,
        storage=storage,
        inquiry_id="inq_20260501120000_deadbeef",
    )

    assert result.inquiry_id == "inq_20260501120000_deadbeef"
    assert result.processing_error == "triage failed"
    assert result.status is None
    assert result.ticket_saved is True
    assert result.ticket_path == tmp_path / "tickets" / "inq_20260501120000_deadbeef.json"

    ticket = json.loads(result.ticket_path.read_text())
    assert ticket["processing_error"] == "triage failed"

    log = json.loads((tmp_path / "logs" / "agent_log.jsonl").read_text().splitlines()[0])
    assert log["processing_error"] == "triage failed"


@pytest.mark.asyncio
async def test_reply_error_preserves_triage_result_and_logs_error(tmp_path: Path) -> None:
    runner = FakeRunner(reply_error=RuntimeError("reply failed"))
    storage = Storage(tickets_dir=tmp_path / "tickets", logs_dir=tmp_path / "logs")

    result = await process_inquiry("修理依頼", runner=runner, storage=storage)

    assert result.category == Category.REPAIR_REQUEST
    assert result.reply_agent_called is True
    assert result.reply_draft is None
    assert result.ticket_saved is True
    assert result.processing_error == "reply failed"

    ticket = json.loads(result.ticket_path.read_text(encoding="utf-8"))
    assert ticket["processing_error"] == "reply failed"

    log = json.loads((tmp_path / "logs" / "agent_log.jsonl").read_text().splitlines()[0])
    assert log["processing_error"] == "reply failed"


@pytest.mark.asyncio
async def test_reply_error_saves_confirmation_ticket_when_ticket_not_required(
    tmp_path: Path,
) -> None:
    decision = TriageDecision(
        category=Category.GENERAL_QUESTION,
        urgency=Urgency.MEDIUM,
        status=Status.NO_ACTION_REQUIRED,
        summary="製品仕様に関する一般質問",
        recommended_action="定型回答を確認して返信する。",
        requires_reply=True,
        requires_ticket=False,
        reason="返信は必要だが、後続対応や記録は不要なため。",
    )
    runner = FakeRunner(decision=decision, reply_error=RuntimeError("reply failed"))
    storage = Storage(tickets_dir=tmp_path / "tickets", logs_dir=tmp_path / "logs")

    result = await process_inquiry(
        "製品仕様を教えてください。",
        runner=runner,
        storage=storage,
        inquiry_id="inq_20260501120000_fade1234",
    )

    assert result.requires_ticket is False
    assert result.ticket_saved is True
    assert result.ticket_path == tmp_path / "tickets" / "inq_20260501120000_fade1234.json"
    assert result.processing_error == "reply failed"

    ticket = json.loads(result.ticket_path.read_text(encoding="utf-8"))
    assert ticket["processing_error"] == "reply failed"
    assert ticket["reply_draft"] is None

    log = json.loads((tmp_path / "logs" / "agent_log.jsonl").read_text().splitlines()[0])
    assert log["requires_ticket"] is False
    assert log["ticket_saved"] is True
    assert log["processing_error"] == "reply failed"


@pytest.mark.asyncio
async def test_ticket_save_error_keeps_inquiry_id_and_logs_error(tmp_path: Path) -> None:
    runner = FakeRunner()
    storage = TicketFailingStorage(
        tickets_dir=tmp_path / "tickets",
        logs_dir=tmp_path / "logs",
    )

    result = await process_inquiry(
        "修理依頼",
        runner=runner,
        storage=storage,
        inquiry_id="inq_20260501120000_feedface",
    )

    assert result.inquiry_id == "inq_20260501120000_feedface"
    assert result.ticket_saved is False
    assert result.ticket_path is None
    assert result.processing_error == "ticket failed"

    log = json.loads((tmp_path / "logs" / "agent_log.jsonl").read_text().splitlines()[0])
    assert log["inquiry_id"] == result.inquiry_id
    assert log["ticket_saved"] is False
    assert log["processing_error"] == "ticket failed"


@pytest.mark.asyncio
async def test_log_save_error_keeps_inquiry_id_in_result(tmp_path: Path) -> None:
    runner = FakeRunner()
    storage = LogFailingStorage(
        tickets_dir=tmp_path / "tickets",
        logs_dir=tmp_path / "logs",
    )

    result = await process_inquiry(
        "修理依頼",
        runner=runner,
        storage=storage,
        inquiry_id="inq_20260501120000_cafebabe",
    )

    assert result.inquiry_id == "inq_20260501120000_cafebabe"
    assert result.ticket_saved is True
    assert result.processing_error == "log failed"

    ticket = json.loads(result.ticket_path.read_text(encoding="utf-8"))
    assert ticket["processing_error"] == "log failed"


@pytest.mark.asyncio
async def test_log_save_error_resaves_existing_ticket_with_processing_error(
    tmp_path: Path,
) -> None:
    runner = FakeRunner()
    storage = RecordingLogFailingStorage(
        tickets_dir=tmp_path / "tickets",
        logs_dir=tmp_path / "logs",
    )

    result = await process_inquiry(
        "修理依頼",
        runner=runner,
        storage=storage,
        inquiry_id="inq_20260501120000_abc12345",
    )

    expected_path = tmp_path / "tickets" / "inq_20260501120000_abc12345.json"
    assert storage.saved_ticket_paths == [expected_path, expected_path]
    assert result.ticket_path == expected_path
    assert result.ticket_saved is True
    assert result.processing_error == "log failed"

    ticket = json.loads(expected_path.read_text(encoding="utf-8"))
    assert ticket["processing_error"] == "log failed"
    assert ticket["inquiry_id"] == result.inquiry_id


@pytest.mark.asyncio
async def test_log_save_error_saves_confirmation_ticket_when_ticket_not_required(
    tmp_path: Path,
) -> None:
    decision = TriageDecision(
        category=Category.SALES_EMAIL,
        urgency=Urgency.LOW,
        status=Status.NO_ACTION_REQUIRED,
        summary="営業資料の案内",
        recommended_action="対応不要として記録する。",
        requires_reply=False,
        requires_ticket=False,
        reason="明らかな営業メールのため。",
    )
    runner = FakeRunner(decision=decision)
    storage = LogFailingStorage(
        tickets_dir=tmp_path / "tickets",
        logs_dir=tmp_path / "logs",
    )

    result = await process_inquiry(
        "営業資料をお送りします。",
        runner=runner,
        storage=storage,
        inquiry_id="inq_20260501120000_bead1234",
    )

    assert result.requires_ticket is False
    assert result.ticket_saved is True
    assert result.ticket_path == tmp_path / "tickets" / "inq_20260501120000_bead1234.json"
    assert result.processing_error == "log failed"

    ticket = json.loads(result.ticket_path.read_text(encoding="utf-8"))
    assert ticket["processing_error"] == "log failed"
    assert ticket["status"] == "対応不要"


@pytest.mark.asyncio
async def test_ticket_and_log_save_errors_do_not_escape(tmp_path: Path) -> None:
    runner = FakeRunner()
    storage = TicketAndLogFailingStorage(
        tickets_dir=tmp_path / "tickets",
        logs_dir=tmp_path / "logs",
    )

    result = await process_inquiry(
        "修理依頼",
        runner=runner,
        storage=storage,
        inquiry_id="inq_20260501120000_badf00d1",
    )

    assert result.inquiry_id == "inq_20260501120000_badf00d1"
    assert result.category == Category.REPAIR_REQUEST
    assert result.status == Status.OPEN
    assert result.ticket_saved is False
    assert result.ticket_path is None
    assert result.processing_error == "ticket failed; log failed; ticket failed"
    assert not (tmp_path / "tickets").exists()
    assert not (tmp_path / "logs").exists()
