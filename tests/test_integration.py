from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from inquiry_agent.__main__ import async_main
from inquiry_agent.models import Category, Status, TriageDecision, Urgency


class FakeOpenAIAgentRunner:
    def __init__(
        self,
        *,
        decision: TriageDecision | None = None,
        reply_draft: str = "お問い合わせありがとうございます。確認のうえご連絡します。",
        triage_error: Exception | None = None,
    ) -> None:
        self.decision = decision or make_decision()
        self.reply_draft = reply_draft
        self.triage_error = triage_error
        self.triage_calls = 0
        self.reply_calls = 0

    async def triage(self, email_body: str) -> TriageDecision:
        self.triage_calls += 1
        if self.triage_error is not None:
            raise self.triage_error
        return self.decision

    async def draft_reply(self, email_body: str, decision: TriageDecision) -> str:
        self.reply_calls += 1
        return self.reply_draft


def make_decision(**overrides: Any) -> TriageDecision:
    data: dict[str, Any] = {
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


def parse_cli_output(output: str) -> dict[str, str]:
    return dict(line.split(": ", 1) for line in output.splitlines())


def read_log_records(tmp_path: Path) -> list[dict[str, Any]]:
    log_path = tmp_path / "logs" / "agent_log.jsonl"
    return [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
    ]


def use_fake_runner(
    monkeypatch: pytest.MonkeyPatch,
    runner: FakeOpenAIAgentRunner,
) -> None:
    monkeypatch.setattr("inquiry_agent.pipeline.OpenAIAgentRunner", lambda: runner)


def use_fixed_inquiry_ids(monkeypatch: pytest.MonkeyPatch, *inquiry_ids: str) -> None:
    ids = iter(inquiry_ids)
    monkeypatch.setattr("inquiry_agent.pipeline.generate_inquiry_id", lambda: next(ids))


@pytest.mark.asyncio
async def test_cli_text_repair_request_creates_reply_ticket_and_log(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    use_fixed_inquiry_ids(monkeypatch, "inq_20260501120000_11111111")
    runner = FakeOpenAIAgentRunner(reply_draft="修理受付に必要な情報を確認してご連絡します。")
    use_fake_runner(monkeypatch, runner)

    exit_code = await async_main(["--text", "修理をお願いしたいです。"])

    assert exit_code == 0
    cli = parse_cli_output(capsys.readouterr().out)
    assert cli["inquiry_id"] == "inq_20260501120000_11111111"
    assert cli["category"] == "修理依頼"
    assert cli["reply_draft"] == "修理受付に必要な情報を確認してご連絡します。"
    assert cli["ticket_saved"] == "true"
    assert cli["ticket_path"] == "tickets/inq_20260501120000_11111111.json"
    assert cli["processing_error"] == "null"
    assert runner.triage_calls == 1
    assert runner.reply_calls == 1

    ticket_path = tmp_path / cli["ticket_path"]
    ticket = json.loads(ticket_path.read_text(encoding="utf-8"))
    logs = read_log_records(tmp_path)

    assert ticket["inquiry_id"] == cli["inquiry_id"]
    assert ticket["reply_draft"] == cli["reply_draft"]
    assert len(logs) == 1
    assert logs[0]["inquiry_id"] == cli["inquiry_id"]
    assert logs[0]["ticket_path"] == cli["ticket_path"]
    assert logs[0]["requires_reply"] is True
    assert logs[0]["requires_ticket"] is True


@pytest.mark.asyncio
async def test_cli_file_sales_email_skips_reply_and_ticket_but_logs_control_fields(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    use_fixed_inquiry_ids(monkeypatch, "inq_20260501120001_22222222")
    sample = tmp_path / "sales_email.txt"
    sample.write_text("製造業向けの新規顧客開拓支援サービスのご案内です。", encoding="utf-8")
    runner = FakeOpenAIAgentRunner(
        decision=make_decision(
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
    use_fake_runner(monkeypatch, runner)

    exit_code = await async_main(["--file", str(sample)])

    assert exit_code == 0
    cli = parse_cli_output(capsys.readouterr().out)
    assert cli["category"] == "営業メール"
    assert cli["reply_draft"] == "null"
    assert cli["ticket_saved"] == "false"
    assert cli["ticket_path"] == "null"
    assert not (tmp_path / "tickets").exists()
    assert runner.reply_calls == 0

    logs = read_log_records(tmp_path)
    assert len(logs) == 1
    assert logs[0]["reason"] == "明らかな営業メールのため。"
    assert logs[0]["requires_reply"] is False
    assert logs[0]["requires_ticket"] is False
    assert logs[0]["reply_agent_called"] is False


@pytest.mark.asyncio
async def test_cli_file_ec_notification_creates_ticket_without_reply(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    use_fixed_inquiry_ids(monkeypatch, "inq_20260501120002_33333333")
    sample = tmp_path / "ec_order_notification.txt"
    sample.write_text("ECサイトで注文が完了しました。注文番号はTEST-001です。", encoding="utf-8")
    runner = FakeOpenAIAgentRunner(
        decision=make_decision(
            category=Category.EC_NOTIFICATION,
            urgency=Urgency.LOW,
            status=Status.NEEDS_REVIEW,
            summary="ECサイトの注文完了通知",
            recommended_action="注文内容を確認し、記録する。",
            requires_reply=False,
            requires_ticket=True,
            reason="返信相手はいないが、記録が必要な通知のため。",
        )
    )
    use_fake_runner(monkeypatch, runner)

    exit_code = await async_main(["--file", str(sample)])

    assert exit_code == 0
    cli = parse_cli_output(capsys.readouterr().out)
    assert cli["category"] == "EC関連通知"
    assert cli["reply_draft"] == "null"
    assert cli["ticket_saved"] == "true"
    assert runner.reply_calls == 0

    ticket = json.loads((tmp_path / cli["ticket_path"]).read_text(encoding="utf-8"))
    assert ticket["inquiry_id"] == cli["inquiry_id"]
    assert ticket["reply_draft"] is None
    assert ticket["category"] == "EC関連通知"


@pytest.mark.asyncio
async def test_cli_consecutive_runs_append_jsonl_and_keep_unique_inquiry_ids(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    use_fixed_inquiry_ids(
        monkeypatch,
        "inq_20260501120003_44444444",
        "inq_20260501120004_55555555",
    )
    first_runner = FakeOpenAIAgentRunner()
    second_runner = FakeOpenAIAgentRunner(
        decision=make_decision(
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
    runners = iter([first_runner, second_runner])
    monkeypatch.setattr("inquiry_agent.pipeline.OpenAIAgentRunner", lambda: next(runners))

    first_exit_code = await async_main(["--text", "修理をお願いしたいです。"])
    first_cli = parse_cli_output(capsys.readouterr().out)
    second_exit_code = await async_main(["--text", "営業資料をお送りします。"])
    second_cli = parse_cli_output(capsys.readouterr().out)

    assert first_exit_code == 0
    assert second_exit_code == 0
    assert first_cli["inquiry_id"] != second_cli["inquiry_id"]

    logs = read_log_records(tmp_path)
    assert len(logs) == 2
    assert [record["inquiry_id"] for record in logs] == [
        first_cli["inquiry_id"],
        second_cli["inquiry_id"],
    ]
    assert logs[0]["ticket_saved"] is True
    assert logs[1]["ticket_saved"] is False


@pytest.mark.asyncio
async def test_cli_triage_error_returns_one_and_saves_error_log_and_confirmation_ticket(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    use_fixed_inquiry_ids(monkeypatch, "inq_20260501120005_66666666")
    runner = FakeOpenAIAgentRunner(triage_error=RuntimeError("triage failed"))
    use_fake_runner(monkeypatch, runner)

    exit_code = await async_main(["--text", "問い合わせ本文"])

    assert exit_code == 1
    cli = parse_cli_output(capsys.readouterr().out)
    assert cli["inquiry_id"] == "inq_20260501120005_66666666"
    assert cli["status"] == "null"
    assert cli["processing_error"] == "triage failed"
    assert cli["ticket_saved"] == "true"
    assert "triage failed" not in cli["status"]

    ticket = json.loads((tmp_path / cli["ticket_path"]).read_text(encoding="utf-8"))
    logs = read_log_records(tmp_path)
    assert ticket["inquiry_id"] == cli["inquiry_id"]
    assert ticket["status"] is None
    assert ticket["processing_error"] == "triage failed"
    assert len(logs) == 1
    assert logs[0]["inquiry_id"] == cli["inquiry_id"]
    assert logs[0]["status"] is None
    assert logs[0]["processing_error"] == "triage failed"
