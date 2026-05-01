from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from pydantic import ValidationError

from inquiry_agent.agents import (
    DEFAULT_MODEL,
    REPLY_INSTRUCTIONS,
    TRIAGE_INSTRUCTIONS,
    OpenAIAgentRunner,
)
from inquiry_agent.models import Category, ReplyDraft, Status, TriageDecision, Urgency


@dataclass
class FakeRunResult:
    final_output: Any


class RecordingAgentRun:
    def __init__(self, *outputs: Any, error: Exception | None = None) -> None:
        self.outputs = list(outputs)
        self.error = error
        self.calls: list[tuple[Any, str]] = []

    async def __call__(self, agent: Any, input_text: str) -> FakeRunResult:
        self.calls.append((agent, input_text))
        if self.error is not None:
            raise self.error
        return FakeRunResult(self.outputs.pop(0))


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


def make_decision_dict(**overrides: Any) -> dict[str, Any]:
    data = make_decision().model_dump(mode="json")
    data.update(overrides)
    return data


@pytest.mark.asyncio
async def test_triage_returns_structured_output_instance_without_revalidation() -> None:
    decision = make_decision()
    run_agent = RecordingAgentRun(decision)
    runner = OpenAIAgentRunner(model="test-model", run_agent=run_agent)

    result = await runner.triage("修理をお願いしたいです。")

    assert result is decision
    assert len(run_agent.calls) == 1
    agent, input_text = run_agent.calls[0]
    assert input_text == "修理をお願いしたいです。"
    assert agent.name == "Inquiry triage agent"
    assert agent.instructions == TRIAGE_INSTRUCTIONS
    assert agent.model == "test-model"
    assert agent.output_type is TriageDecision
    assert agent.tools == []
    assert agent.handoffs == []


@pytest.mark.asyncio
async def test_triage_validates_dict_output() -> None:
    run_agent = RecordingAgentRun(
        make_decision_dict(category="一般質問", urgency="中", status="要確認")
    )
    runner = OpenAIAgentRunner(model="test-model", run_agent=run_agent)

    result = await runner.triage("仕様について質問があります。\n型番はA-100です。")

    assert result.category is Category.GENERAL_QUESTION
    assert result.urgency is Urgency.MEDIUM
    assert result.status is Status.NEEDS_REVIEW
    assert run_agent.calls[0][1] == "仕様について質問があります。\n型番はA-100です。"


@pytest.mark.asyncio
async def test_triage_uses_default_model_when_env_is_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("INQUIRY_AGENT_MODEL", raising=False)
    run_agent = RecordingAgentRun(make_decision())
    runner = OpenAIAgentRunner(run_agent=run_agent)

    await runner.triage("本文")

    agent, _ = run_agent.calls[0]
    assert agent.model == DEFAULT_MODEL


@pytest.mark.asyncio
async def test_triage_uses_model_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("INQUIRY_AGENT_MODEL", "env-model")
    run_agent = RecordingAgentRun(make_decision())
    runner = OpenAIAgentRunner(run_agent=run_agent)

    await runner.triage("本文")

    agent, _ = run_agent.calls[0]
    assert agent.model == "env-model"


@pytest.mark.asyncio
async def test_triage_propagates_sdk_run_error() -> None:
    run_agent = RecordingAgentRun(error=RuntimeError("sdk failed"))
    runner = OpenAIAgentRunner(model="test-model", run_agent=run_agent)

    with pytest.raises(RuntimeError, match="sdk failed"):
        await runner.triage("本文")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_output",
    [
        make_decision_dict(category="未定義"),
        make_decision_dict(urgency="最高"),
        make_decision_dict(status="対応済"),
        make_decision_dict(requires_reply="true"),
        make_decision_dict(requires_ticket="false"),
        make_decision_dict(summary="   "),
        make_decision_dict(recommended_action=""),
        make_decision_dict(reason="   "),
    ],
)
async def test_triage_rejects_invalid_structured_output(bad_output: dict[str, Any]) -> None:
    run_agent = RecordingAgentRun(bad_output)
    runner = OpenAIAgentRunner(model="test-model", run_agent=run_agent)

    with pytest.raises(ValidationError):
        await runner.triage("本文")


@pytest.mark.asyncio
@pytest.mark.parametrize("category", list(Category))
@pytest.mark.parametrize("urgency", list(Urgency))
@pytest.mark.parametrize("status", list(Status))
async def test_triage_accepts_all_enum_values(
    category: Category,
    urgency: Urgency,
    status: Status,
) -> None:
    run_agent = RecordingAgentRun(
        make_decision_dict(category=category.value, urgency=urgency.value, status=status.value)
    )
    runner = OpenAIAgentRunner(model="test-model", run_agent=run_agent)

    result = await runner.triage("本文")

    assert result.category is category
    assert result.urgency is urgency
    assert result.status is status


@pytest.mark.asyncio
async def test_draft_reply_uses_same_run_boundary_and_validates_reply_output() -> None:
    decision = make_decision()
    run_agent = RecordingAgentRun({"reply_draft": "確認してご連絡します。"})
    runner = OpenAIAgentRunner(model="test-model", run_agent=run_agent)
    email_body = "修理依頼本文\n型番はA-100です。"

    reply = await runner.draft_reply(email_body, decision)

    assert reply == "確認してご連絡します。"
    agent, prompt = run_agent.calls[0]
    assert agent.name == "Inquiry reply draft agent"
    assert agent.instructions == REPLY_INSTRUCTIONS
    assert agent.model == "test-model"
    assert agent.output_type is ReplyDraft
    assert agent.tools == []
    assert agent.handoffs == []
    assert "問い合わせ本文:\n修理依頼本文\n型番はA-100です。" in prompt
    assert "一次判断:" in prompt


@pytest.mark.asyncio
async def test_draft_reply_accepts_structured_output_instance() -> None:
    decision = make_decision()
    run_agent = RecordingAgentRun(ReplyDraft(reply_draft="確認後に改めてご連絡します。"))
    runner = OpenAIAgentRunner(model="test-model", run_agent=run_agent)

    reply = await runner.draft_reply("修理依頼本文", decision)

    assert reply == "確認後に改めてご連絡します。"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "bad_output",
    [
        {"reply_draft": ""},
        {"reply_draft": "   "},
        {"message": "確認してご連絡します。"},
    ],
)
async def test_draft_reply_rejects_invalid_reply_output(bad_output: dict[str, str]) -> None:
    decision = make_decision()
    run_agent = RecordingAgentRun(bad_output)
    runner = OpenAIAgentRunner(model="test-model", run_agent=run_agent)

    with pytest.raises(ValidationError):
        await runner.draft_reply("修理依頼本文", decision)
