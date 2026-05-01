from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from inquiry_agent.__main__ import async_main
from inquiry_agent.models import Category, InquiryResult, Status, TriageDecision, Urgency
from inquiry_agent.storage import Storage


class FakeOpenAIAgentRunner:
    def __init__(
        self,
        *,
        decision: TriageDecision | None = None,
        reply_draft: str = "お問い合わせありがとうございます。確認のうえご連絡します。",
        triage_error: Exception | None = None,
        reply_error: Exception | None = None,
    ) -> None:
        self.decision = decision or make_decision()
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
    def __init__(self) -> None:
        super().__init__()
        self.saved_ticket_paths: list[Path] = []

    def save_ticket(self, result: InquiryResult) -> Path:
        path = super().save_ticket(result)
        self.saved_ticket_paths.append(path)
        return path

    def append_log(self, result: InquiryResult) -> Path:
        raise OSError("log failed")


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


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def read_log_records(tmp_path: Path) -> list[dict[str, Any]]:
    log_path = tmp_path / "logs" / "agent_log.jsonl"
    return [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]


def use_fake_runner(monkeypatch: pytest.MonkeyPatch, runner: FakeOpenAIAgentRunner) -> None:
    monkeypatch.setattr("inquiry_agent.pipeline.OpenAIAgentRunner", lambda: runner)


def use_fixed_inquiry_ids(monkeypatch: pytest.MonkeyPatch, *inquiry_ids: str) -> None:
    ids = iter(inquiry_ids)
    monkeypatch.setattr("inquiry_agent.pipeline.generate_inquiry_id", lambda: next(ids))


@pytest.mark.asyncio
async def test_st001_text_repair_request_outputs_reply_ticket_and_log(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    use_fixed_inquiry_ids(monkeypatch, "inq_20260501130000_11111111")
    runner = FakeOpenAIAgentRunner(reply_draft="修理受付に必要な情報を確認してご連絡します。")
    use_fake_runner(monkeypatch, runner)

    exit_code = await async_main(["--text", "修理をお願いしたいです。"])

    assert exit_code == 0
    cli = parse_cli_output(capsys.readouterr().out)
    assert cli["inquiry_id"] == "inq_20260501130000_11111111"
    assert cli["category"] == "修理依頼"
    assert cli["urgency"] == "高"
    assert cli["status"] == "未対応"
    assert cli["reply_draft"] == "修理受付に必要な情報を確認してご連絡します。"
    assert cli["ticket_saved"] == "true"
    assert cli["ticket_path"] == "tickets/inq_20260501130000_11111111.json"
    assert cli["processing_error"] == "null"
    assert runner.triage_calls == 1
    assert runner.reply_calls == 1

    ticket = read_json(tmp_path / cli["ticket_path"])
    logs = read_log_records(tmp_path)
    assert ticket["inquiry_id"] == cli["inquiry_id"]
    assert ticket["reply_draft"] == cli["reply_draft"]
    assert ticket["processing_error"] is None
    assert len(logs) == 1
    assert logs[0]["inquiry_id"] == cli["inquiry_id"]
    assert logs[0]["reason"] == "顧客から修理依頼があり、返信と後続対応が必要。"
    assert logs[0]["requires_reply"] is True
    assert logs[0]["requires_ticket"] is True
    assert logs[0]["reply_agent_called"] is True


@pytest.mark.asyncio
async def test_st002_file_sales_email_skips_reply_and_ticket_but_logs(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    use_fixed_inquiry_ids(monkeypatch, "inq_20260501130001_22222222")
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
    assert cli["processing_error"] == "null"
    assert not (tmp_path / "tickets").exists()
    assert runner.reply_calls == 0

    logs = read_log_records(tmp_path)
    assert len(logs) == 1
    assert logs[0]["reason"] == "明らかな営業メールのため。"
    assert logs[0]["requires_reply"] is False
    assert logs[0]["requires_ticket"] is False
    assert logs[0]["reply_agent_called"] is False


@pytest.mark.asyncio
async def test_st003_file_ec_notification_creates_ticket_without_reply(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    use_fixed_inquiry_ids(monkeypatch, "inq_20260501130002_33333333")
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

    ticket = read_json(tmp_path / cli["ticket_path"])
    logs = read_log_records(tmp_path)
    assert ticket["reply_draft"] is None
    assert logs[0]["requires_reply"] is False
    assert logs[0]["requires_ticket"] is True
    assert logs[0]["reply_agent_called"] is False


@pytest.mark.asyncio
async def test_st004_consecutive_runs_append_jsonl_and_keep_unique_inquiry_ids(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    use_fixed_inquiry_ids(
        monkeypatch,
        "inq_20260501130003_44444444",
        "inq_20260501130004_55555555",
    )
    runners = iter(
        [
            FakeOpenAIAgentRunner(),
            FakeOpenAIAgentRunner(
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
            ),
        ]
    )
    monkeypatch.setattr("inquiry_agent.pipeline.OpenAIAgentRunner", lambda: next(runners))

    first_exit_code = await async_main(["--text", "修理をお願いしたいです。"])
    first_cli = parse_cli_output(capsys.readouterr().out)
    second_exit_code = await async_main(["--text", "営業資料をお送りします。"])
    second_cli = parse_cli_output(capsys.readouterr().out)

    assert first_exit_code == 0
    assert second_exit_code == 0
    assert first_cli["inquiry_id"] != second_cli["inquiry_id"]
    assert (tmp_path / first_cli["ticket_path"]).is_file()
    assert second_cli["ticket_path"] == "null"

    log_lines = (tmp_path / "logs" / "agent_log.jsonl").read_text(encoding="utf-8").splitlines()
    logs = [json.loads(line) for line in log_lines]
    assert len(logs) == 2
    assert [record["inquiry_id"] for record in logs] == [
        first_cli["inquiry_id"],
        second_cli["inquiry_id"],
    ]
    assert logs[0]["ticket_saved"] is True
    assert logs[1]["ticket_saved"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("argv", "expected_error"),
    [
        ([], "one of the arguments --text --file is required"),
        (["--text", "本文", "--file", "sample.txt"], "not allowed with argument --text"),
        (["--file", "missing.txt"], "問い合わせ本文ファイルを読み込めません"),
        (["--text", "   "], "問い合わせ本文が空です。"),
        (["--file", "empty.txt"], "問い合わせ本文が空です。"),
    ],
)
async def test_st005_cli_input_validation_stops_before_processing(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
    argv: list[str],
    expected_error: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "sample.txt").write_text("本文", encoding="utf-8")
    (tmp_path / "empty.txt").write_text("   \n", encoding="utf-8")

    async def fail_if_called(email_body: str) -> InquiryResult:
        raise AssertionError(f"process_inquiry should not be called: {email_body}")

    monkeypatch.setattr("inquiry_agent.__main__.process_inquiry", fail_if_called)

    with pytest.raises(SystemExit) as exc_info:
        await async_main(argv)

    assert exc_info.value.code == 2
    captured = capsys.readouterr()
    assert expected_error in captured.err
    assert not (tmp_path / "tickets").exists()
    assert not (tmp_path / "logs").exists()


@pytest.mark.asyncio
async def test_st006_triage_error_returns_one_and_saves_confirmation_ticket(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    use_fixed_inquiry_ids(monkeypatch, "inq_20260501130005_66666666")
    runner = FakeOpenAIAgentRunner(triage_error=RuntimeError("triage failed"))
    use_fake_runner(monkeypatch, runner)

    exit_code = await async_main(["--text", "問い合わせ本文"])

    assert exit_code == 1
    cli = parse_cli_output(capsys.readouterr().out)
    assert cli["status"] == "null"
    assert cli["processing_error"] == "triage failed"
    assert "triage failed" not in cli["status"]
    assert cli["ticket_saved"] == "true"

    ticket = read_json(tmp_path / cli["ticket_path"])
    logs = read_log_records(tmp_path)
    assert ticket["status"] is None
    assert ticket["processing_error"] == "triage failed"
    assert logs[0]["status"] is None
    assert logs[0]["processing_error"] == "triage failed"


@pytest.mark.asyncio
async def test_st007_reply_error_preserves_triage_result_and_records_error(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    use_fixed_inquiry_ids(monkeypatch, "inq_20260501130006_77777777")
    runner = FakeOpenAIAgentRunner(reply_error=RuntimeError("reply failed"))
    use_fake_runner(monkeypatch, runner)

    exit_code = await async_main(["--text", "修理をお願いしたいです。"])

    assert exit_code == 1
    cli = parse_cli_output(capsys.readouterr().out)
    assert cli["category"] == "修理依頼"
    assert cli["status"] == "未対応"
    assert cli["reply_draft"] == "null"
    assert cli["processing_error"] == "reply failed"

    ticket = read_json(tmp_path / cli["ticket_path"])
    logs = read_log_records(tmp_path)
    assert ticket["category"] == "修理依頼"
    assert ticket["processing_error"] == "reply failed"
    assert logs[0]["reply_agent_called"] is True
    assert logs[0]["processing_error"] == "reply failed"


@pytest.mark.asyncio
async def test_st008_ticket_save_error_is_reported_in_cli_and_log(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    use_fixed_inquiry_ids(monkeypatch, "inq_20260501130007_88888888")
    use_fake_runner(monkeypatch, FakeOpenAIAgentRunner())
    monkeypatch.setattr("inquiry_agent.pipeline.Storage", TicketFailingStorage)

    exit_code = await async_main(["--text", "修理をお願いしたいです。"])

    assert exit_code == 1
    cli = parse_cli_output(capsys.readouterr().out)
    assert cli["ticket_saved"] == "false"
    assert cli["ticket_path"] == "null"
    assert cli["processing_error"] == "ticket failed"
    assert not (tmp_path / "tickets").exists()

    logs = read_log_records(tmp_path)
    assert logs[0]["ticket_saved"] is False
    assert logs[0]["processing_error"] == "ticket failed"


@pytest.mark.asyncio
async def test_st009_log_save_error_returns_cli_and_resaves_existing_ticket(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    use_fixed_inquiry_ids(monkeypatch, "inq_20260501130008_99999999")
    use_fake_runner(monkeypatch, FakeOpenAIAgentRunner())
    storage = LogFailingStorage()
    monkeypatch.setattr("inquiry_agent.pipeline.Storage", lambda: storage)

    exit_code = await async_main(["--text", "修理をお願いしたいです。"])

    assert exit_code == 1
    cli = parse_cli_output(capsys.readouterr().out)
    assert cli["ticket_saved"] == "true"
    assert cli["processing_error"] == "log failed"
    assert storage.saved_ticket_paths == [
        Path("tickets/inq_20260501130008_99999999.json"),
        Path("tickets/inq_20260501130008_99999999.json"),
    ]

    ticket = read_json(tmp_path / cli["ticket_path"])
    assert ticket["processing_error"] == "log failed"
    assert not (tmp_path / "logs").exists()


@pytest.mark.asyncio
async def test_st010_multiline_file_body_keeps_one_json_line_per_inquiry(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    use_fixed_inquiry_ids(monkeypatch, "inq_20260501130009_aaaaaaaa")
    sample = tmp_path / "multiline.txt"
    sample.write_text("1行目: 問い合わせ\n2行目: 型番A-100\n3行目: 補足\n", encoding="utf-8")
    runner = FakeOpenAIAgentRunner(
        decision=make_decision(
            category=Category.GENERAL_QUESTION,
            urgency=Urgency.MEDIUM,
            status=Status.NEEDS_REVIEW,
            summary="複数行の一般問い合わせ",
            recommended_action="担当者が内容を確認する。",
            requires_reply=False,
            requires_ticket=False,
            reason="確認は必要だが、このケースでは記録用チケット不要と判断。",
        )
    )
    use_fake_runner(monkeypatch, runner)

    exit_code = await async_main(["--file", str(sample)])

    assert exit_code == 0
    cli = parse_cli_output(capsys.readouterr().out)
    assert cli["processing_error"] == "null"
    assert cli["ticket_saved"] == "false"

    raw_log = (tmp_path / "logs" / "agent_log.jsonl").read_text(encoding="utf-8")
    lines = raw_log.splitlines()
    assert len(lines) == 1
    assert "\\n" in lines[0]
    log = json.loads(lines[0])
    assert log["email_body"] == "1行目: 問い合わせ\n2行目: 型番A-100\n3行目: 補足\n"
