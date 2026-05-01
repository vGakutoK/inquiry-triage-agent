from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from inquiry_agent.models import ReplyDraft, TriageDecision

DEFAULT_MODEL = "gpt-5.5"

TRIAGE_INSTRUCTIONS = """
小規模製造業に届いた問い合わせメール本文を一次判断してください。
判断結果は指定された構造化出力のみで返してください。

制約:
- category, urgency, status は許可値から選ぶ。
- status は「対応不要」「要確認」「未対応」のみ。「対応済」は使わない。
- エラー情報を status に入れない。
- 副作用のある処理、ファイル保存、メール送信、外部更新は行わない。
- 返信案が必要な場合は requires_reply=true にする。
- 後続対応または記録が必要な場合は requires_ticket=true にする。
- 明らかな営業メール、迷惑メール、ニュースレターは原則 requires_reply=false, requires_ticket=false。

判断基準:
- 修理依頼、購入依頼、不具合・クレーム、ECサイトからの緊急対応依頼、
  至急対応依頼は原則 urgency=高, status=未対応,
  requires_reply=true, requires_ticket=true。
- 一般質問、資料請求、通常の確認依頼は原則 urgency=中 とし、
  返信や後続対応が必要なら status=未対応 または 要確認にする。
- ECサイトの購入完了通知や発送通知などの自動通知は、返信相手がいないため
  requires_reply=false。記録や社内確認だけが必要な場合は
  urgency=低, status=要確認, requires_ticket=true。
- 営業メール、迷惑メール、ニュースレター、明らかな対応不要通知は
  urgency=低, status=対応不要, requires_reply=false, requires_ticket=false。
""".strip()

REPLY_INSTRUCTIONS = """
担当者が確認・修正して使える日本語の返信案を作成してください。

制約:
- 実際のメール送信は行わない。
- 修理可否、納期、費用、在庫状況、社内確認が必要な事項を断定しない。
- 必要に応じて、担当者が確認後に連絡する表現にする。
- 丁寧で簡潔な文面にする。
""".strip()


class AgentRunner(Protocol):
    async def triage(self, email_body: str) -> TriageDecision:
        """Return a structured triage decision for the inquiry body."""

    async def draft_reply(self, email_body: str, decision: TriageDecision) -> str:
        """Return a draft reply for inquiries that require a reply."""


class AgentRunResult(Protocol):
    final_output: Any


AgentRunCallable = Callable[[Any, str], Awaitable[AgentRunResult]]


async def run_openai_agent(agent: Any, input_text: str) -> AgentRunResult:
    from agents import Runner

    return await Runner.run(agent, input_text)


class OpenAIAgentRunner:
    def __init__(
        self,
        *,
        model: str | None = None,
        run_agent: AgentRunCallable | None = None,
    ) -> None:
        self.model = model or os.getenv("INQUIRY_AGENT_MODEL", DEFAULT_MODEL)
        self._run_agent = run_agent or run_openai_agent

    async def triage(self, email_body: str) -> TriageDecision:
        result = await self._run_agent(self._build_triage_agent(), email_body)
        return self._coerce_triage_output(result.final_output)

    async def draft_reply(self, email_body: str, decision: TriageDecision) -> str:
        prompt = (
            "問い合わせ本文:\n"
            f"{email_body}\n\n"
            "一次判断:\n"
            f"{decision.model_dump_json(indent=2)}"
        )
        result = await self._run_agent(self._build_reply_agent(), prompt)
        if isinstance(result.final_output, ReplyDraft):
            return result.final_output.reply_draft
        return ReplyDraft.model_validate(result.final_output).reply_draft

    def _build_triage_agent(self) -> Any:
        from agents import Agent

        return Agent(
            name="Inquiry triage agent",
            instructions=TRIAGE_INSTRUCTIONS,
            model=self.model,
            output_type=TriageDecision,
        )

    def _build_reply_agent(self) -> Any:
        from agents import Agent

        return Agent(
            name="Inquiry reply draft agent",
            instructions=REPLY_INSTRUCTIONS,
            model=self.model,
            output_type=ReplyDraft,
        )

    def _coerce_triage_output(self, final_output: Any) -> TriageDecision:
        if isinstance(final_output, TriageDecision):
            return final_output
        return TriageDecision.model_validate(final_output)
