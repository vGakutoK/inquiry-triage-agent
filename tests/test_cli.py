from __future__ import annotations

import os
from pathlib import Path

import pytest

from inquiry_agent.__main__ import (
    async_main,
    build_parser,
    format_cli_output,
    load_email_body,
    load_environment,
)
from inquiry_agent.models import Category, InquiryResult, Status, Urgency


def test_load_email_body_from_text() -> None:
    args = build_parser().parse_args(["--text", "問い合わせ本文"])

    assert load_email_body(args) == "問い合わせ本文"


def test_load_email_body_from_file(tmp_path: Path) -> None:
    sample = tmp_path / "sample.txt"
    sample.write_text("ファイル本文", encoding="utf-8")
    args = build_parser().parse_args(["--file", str(sample)])

    assert load_email_body(args) == "ファイル本文"


def test_load_email_body_from_file_preserves_newlines(tmp_path: Path) -> None:
    sample = tmp_path / "sample.txt"
    sample.write_text("1行目\n2行目\n", encoding="utf-8")
    args = build_parser().parse_args(["--file", str(sample)])

    assert load_email_body(args) == "1行目\n2行目\n"


def test_load_email_body_from_text_preserves_surrounding_whitespace() -> None:
    args = build_parser().parse_args(["--text", "  問い合わせ本文  "])

    assert load_email_body(args) == "  問い合わせ本文  "


def test_empty_body_is_error() -> None:
    args = build_parser().parse_args(["--text", "   "])

    with pytest.raises(ValueError, match="問い合わせ本文が空です。"):
        load_email_body(args)


@pytest.mark.parametrize("content", ["", " \n\t "])
def test_empty_file_body_is_error(tmp_path: Path, content: str) -> None:
    sample = tmp_path / "sample.txt"
    sample.write_text(content, encoding="utf-8")
    args = build_parser().parse_args(["--file", str(sample)])

    with pytest.raises(ValueError, match="問い合わせ本文が空です。"):
        load_email_body(args)


def test_missing_file_is_readable_error(tmp_path: Path) -> None:
    missing = tmp_path / "missing.txt"
    args = build_parser().parse_args(["--file", str(missing)])

    with pytest.raises(ValueError, match="問い合わせ本文ファイルを読み込めません"):
        load_email_body(args)


def test_directory_file_argument_is_readable_error(tmp_path: Path) -> None:
    args = build_parser().parse_args(["--file", str(tmp_path)])

    with pytest.raises(ValueError, match="問い合わせ本文ファイルを読み込めません"):
        load_email_body(args)


def test_load_environment_reads_dotenv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    (tmp_path / ".env").write_text("OPENAI_API_KEY=sk-test\n", encoding="utf-8")

    load_environment()

    assert os.environ["OPENAI_API_KEY"] == "sk-test"


def test_load_environment_does_not_override_existing_values(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("INQUIRY_AGENT_MODEL", "custom-model")
    (tmp_path / ".env").write_text("INQUIRY_AGENT_MODEL=gpt-5.5\n", encoding="utf-8")

    load_environment()

    assert os.environ["INQUIRY_AGENT_MODEL"] == "custom-model"


def test_load_environment_allows_missing_dotenv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("INQUIRY_AGENT_MODEL", raising=False)

    load_environment()

    assert "OPENAI_API_KEY" not in os.environ
    assert "INQUIRY_AGENT_MODEL" not in os.environ


def test_load_environment_allows_empty_dotenv(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("INQUIRY_AGENT_MODEL", raising=False)
    (tmp_path / ".env").write_text("", encoding="utf-8")

    load_environment()

    assert "OPENAI_API_KEY" not in os.environ
    assert "INQUIRY_AGENT_MODEL" not in os.environ


def test_text_and_file_are_mutually_exclusive(tmp_path: Path) -> None:
    sample = tmp_path / "sample.txt"
    sample.write_text("本文", encoding="utf-8")

    with pytest.raises(SystemExit):
        build_parser().parse_args(["--text", "本文", "--file", str(sample)])


def test_missing_input_is_error() -> None:
    with pytest.raises(SystemExit):
        build_parser().parse_args([])


def test_format_cli_output_order_and_nulls() -> None:
    result = InquiryResult(
        inquiry_id="inq_20260501120000_12345678",
        email_body="営業メール",
        category=Category.SALES_EMAIL,
        urgency=Urgency.LOW,
        status=Status.NO_ACTION_REQUIRED,
        summary="営業資料の案内",
        recommended_action="対応不要。",
        requires_reply=False,
        requires_ticket=False,
        reason="営業メールのため。",
        reply_draft=None,
        ticket_saved=False,
        ticket_path=None,
        processing_error=None,
        created_at="2026-05-01T12:00:00+09:00",
    )

    output = format_cli_output(result)

    assert output.splitlines() == [
        "inquiry_id: inq_20260501120000_12345678",
        "category: 営業メール",
        "urgency: 低",
        "status: 対応不要",
        "summary: 営業資料の案内",
        "recommended_action: 対応不要。",
        "reply_draft: null",
        "ticket_saved: false",
        "ticket_path: null",
        "processing_error: null",
    ]
    assert "requires_reply" not in output
    assert "reason" not in output


def test_format_cli_output_for_partial_error_result() -> None:
    result = InquiryResult(
        inquiry_id="inq_20260501120000_12345678",
        email_body="問い合わせ本文",
        ticket_saved=True,
        ticket_path=Path("tickets/inq_20260501120000_12345678.json"),
        processing_error="triage failed",
        created_at="2026-05-01T12:00:00+09:00",
    )

    output = format_cli_output(result)

    assert output.splitlines() == [
        "inquiry_id: inq_20260501120000_12345678",
        "category: null",
        "urgency: null",
        "status: null",
        "summary: null",
        "recommended_action: null",
        "reply_draft: null",
        "ticket_saved: true",
        "ticket_path: tickets/inq_20260501120000_12345678.json",
        "processing_error: triage failed",
    ]
    assert "email_body" not in output
    assert "created_at" not in output
    assert "reply_agent_called" not in output


def test_format_cli_output_preserves_newlines_in_text_values() -> None:
    result = InquiryResult(
        inquiry_id="inq_20260501120000_12345678",
        email_body="問い合わせ本文",
        category=Category.GENERAL_QUESTION,
        urgency=Urgency.MEDIUM,
        status=Status.NEEDS_REVIEW,
        summary="1行目\n2行目",
        recommended_action="担当者が確認する。",
        requires_reply=True,
        requires_ticket=True,
        reason="確認が必要なため。",
        reply_draft="返信案1行目\n返信案2行目",
        ticket_saved=False,
        ticket_path=None,
        processing_error=None,
        created_at="2026-05-01T12:00:00+09:00",
    )

    output = format_cli_output(result)

    assert "summary: 1行目\n2行目" in output
    assert "reply_draft: 返信案1行目\n返信案2行目" in output


@pytest.mark.asyncio
async def test_async_main_outputs_result_and_returns_zero(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_process_inquiry(email_body: str) -> InquiryResult:
        assert email_body == "問い合わせ本文"
        return InquiryResult(
            inquiry_id="inq_20260501120000_12345678",
            email_body=email_body,
            category=Category.GENERAL_QUESTION,
            urgency=Urgency.MEDIUM,
            status=Status.NEEDS_REVIEW,
            summary="一般的な問い合わせ",
            recommended_action="担当者が内容を確認する。",
            requires_reply=True,
            requires_ticket=True,
            reason="返信と確認が必要なため。",
            reply_draft="お問い合わせありがとうございます。確認してご連絡します。",
            ticket_saved=True,
            ticket_path=Path("tickets/inq_20260501120000_12345678.json"),
            processing_error=None,
            created_at="2026-05-01T12:00:00+09:00",
        )

    monkeypatch.setattr("inquiry_agent.__main__.process_inquiry", fake_process_inquiry)

    exit_code = await async_main(["--text", "問い合わせ本文"])

    assert exit_code == 0
    assert capsys.readouterr().out.splitlines() == [
        "inquiry_id: inq_20260501120000_12345678",
        "category: 一般質問",
        "urgency: 中",
        "status: 要確認",
        "summary: 一般的な問い合わせ",
        "recommended_action: 担当者が内容を確認する。",
        "reply_draft: お問い合わせありがとうございます。確認してご連絡します。",
        "ticket_saved: true",
        "ticket_path: tickets/inq_20260501120000_12345678.json",
        "processing_error: null",
    ]


@pytest.mark.asyncio
async def test_async_main_loads_dotenv_before_processing(
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("INQUIRY_AGENT_MODEL", raising=False)
    (tmp_path / ".env").write_text("INQUIRY_AGENT_MODEL=env-model\n", encoding="utf-8")

    async def fake_process_inquiry(email_body: str) -> InquiryResult:
        assert email_body == "問い合わせ本文"
        assert os.environ["INQUIRY_AGENT_MODEL"] == "env-model"
        return InquiryResult(
            inquiry_id="inq_20260501120000_12345678",
            email_body=email_body,
            category=Category.GENERAL_QUESTION,
            urgency=Urgency.MEDIUM,
            status=Status.NEEDS_REVIEW,
            summary="一般的な問い合わせ",
            recommended_action="担当者が内容を確認する。",
            requires_reply=False,
            requires_ticket=True,
            reason="確認が必要なため。",
            ticket_saved=True,
            ticket_path=Path("tickets/inq_20260501120000_12345678.json"),
            processing_error=None,
            created_at="2026-05-01T12:00:00+09:00",
        )

    monkeypatch.setattr("inquiry_agent.__main__.process_inquiry", fake_process_inquiry)

    exit_code = await async_main(["--text", "問い合わせ本文"])

    assert exit_code == 0
    assert "processing_error: null" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_async_main_outputs_error_result_and_returns_one(
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_process_inquiry(email_body: str) -> InquiryResult:
        return InquiryResult(
            inquiry_id="inq_20260501120000_12345678",
            email_body=email_body,
            ticket_saved=True,
            ticket_path=Path("tickets/inq_20260501120000_12345678.json"),
            processing_error="triage failed",
            created_at="2026-05-01T12:00:00+09:00",
        )

    monkeypatch.setattr("inquiry_agent.__main__.process_inquiry", fake_process_inquiry)

    exit_code = await async_main(["--text", "問い合わせ本文"])

    assert exit_code == 1
    assert capsys.readouterr().out.splitlines() == [
        "inquiry_id: inq_20260501120000_12345678",
        "category: null",
        "urgency: null",
        "status: null",
        "summary: null",
        "recommended_action: null",
        "reply_draft: null",
        "ticket_saved: true",
        "ticket_path: tickets/inq_20260501120000_12345678.json",
        "processing_error: triage failed",
    ]


@pytest.mark.asyncio
async def test_async_main_input_error_skips_processing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def fake_process_inquiry(email_body: str) -> InquiryResult:
        raise AssertionError("process_inquiry should not be called")

    monkeypatch.setattr("inquiry_agent.__main__.process_inquiry", fake_process_inquiry)

    with pytest.raises(SystemExit) as exc_info:
        await async_main(["--text", "   "])

    assert exc_info.value.code == 2
