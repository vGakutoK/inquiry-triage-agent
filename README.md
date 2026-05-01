# inquiry-triage-agent

小規模製造業に届く問い合わせメール本文をCLIから入力し、OpenAI Agents SDKで一次対応判断を行うPythonアプリケーションです。

問い合わせ内容の分類、緊急度、対応ステータス、要約、推奨対応、返信要否、チケット保存要否を構造化データとして扱います。返信が必要な問い合わせでは返信案を作成し、後続対応または記録が必要な問い合わせではローカルJSONチケットを保存します。すべての処理はJSON Linesログにも記録します。

## 概要

このリポジトリの現在の実装は、動作確認できる最小構成のCLIアプリケーションです。

- `--text` または `--file` で問い合わせ本文を入力する。
- 問い合わせごとに `inq_YYYYMMDDHHMMSS_<uuid8>` 形式の `inquiry_id` を発行する。
- 親エージェントが問い合わせを一次判断し、PydanticモデルとEnumで検証する。
- `requires_reply=true` の場合のみ返信案作成エージェントを呼び出す。
- `requires_ticket=true` の場合のみ通常チケットを `tickets/{inquiry_id}.json` に保存する。
- すべての処理を `logs/agent_log.jsonl` に1問い合わせ1行で追記する。
- エラー時も可能な範囲で `inquiry_id`, `processing_error`, ログ、確認用チケットを残す。

対象外の機能は、メール受信、実際のメール送信、添付ファイル解析、外部チケット管理システム連携、外部ログ管理サービス連携、顧客管理・在庫管理・受注管理連携、UIです。

## プロジェクト構成

```text
.
├── AGENTS.md
├── PLANS.md
├── README.md
├── docs/
│   ├── integration_test_cases.md
│   ├── spec.md
│   ├── system_test_cases.md
│   └── user_test_report.md
├── inquiry_agent/
│   ├── __init__.py
│   ├── __main__.py
│   ├── agents.py
│   ├── models.py
│   ├── pipeline.py
│   └── storage.py
├── samples/
│   ├── ec_order_notification.txt
│   ├── repair_request.txt
│   └── sales_email.txt
├── tests/
├── tickets/
└── logs/
```

- `inquiry_agent/`: CLI、エージェント境界、処理パイプライン、保存処理、Pydanticモデル。
- `samples/`: 手動スモーク確認用のサンプル問い合わせ本文。
- `tests/`: OpenAI APIを呼ばない自動テスト。
- `docs/`: 仕様、テスト観点、ユーザーテスト確認結果。
- `tickets/`: 実行時に生成されるチケットJSON。コミット対象外。
- `logs/`: 実行時に生成されるJSON Linesログ。コミット対象外。

## 前提環境

- Python 3.12以上
- uv
- OpenAI APIキー
  - 通常の自動テストでは不要です。
  - CLIで実際にエージェントを実行する場合に必要です。

主な依存ライブラリは以下です。

- `openai-agents`
- `pydantic`
- `python-dotenv`
- `pytest`
- `pytest-asyncio`
- `ruff`

## セットアップ手順

リポジトリルートで依存関係を同期します。

```bash
uv sync
```

`.env.example` を参考に `.env` を作成します。既存の `.env` がある場合は上書きせず、不足している項目だけ追加してください。

```bash
cp .env.example .env
```

`.env` の例:

```bash
OPENAI_API_KEY="sk-..."
INQUIRY_AGENT_MODEL="gpt-5.5"
```

CLI起動時にはリポジトリ直下の `.env` を自動で読み込みます。既存の環境変数は `.env` で上書きしません。

`INQUIRY_AGENT_MODEL` を指定しない場合、既定モデルは `gpt-5.5` です。

## 操作手順

問い合わせ本文を直接指定して実行します。

```bash
uv run python -m inquiry_agent --text "修理について相談したいです。"
```

UTF-8テキストファイルから問い合わせ本文を読み込むこともできます。

```bash
uv run python -m inquiry_agent --file samples/repair_request.txt
```

手動確認用の代表サンプルは以下です。

```bash
uv run python -m inquiry_agent --file samples/repair_request.txt
uv run python -m inquiry_agent --file samples/sales_email.txt
uv run python -m inquiry_agent --file samples/ec_order_notification.txt
```

ヘルプは以下で確認できます。

```bash
uv run python -m inquiry_agent --help
```

## CLI出力

CLIには主要項目だけを固定順で表示します。

```text
inquiry_id: inq_20260501120000_12345678
category: 修理依頼
urgency: 高
status: 未対応
summary: 修理依頼の問い合わせ
recommended_action: 担当者が内容を確認し、修理受付可否を案内する。
reply_draft: お問い合わせありがとうございます。...
ticket_saved: true
ticket_path: tickets/inq_20260501120000_12345678.json
processing_error: null
```

`reply_draft` は返信不要の場合 `null` です。`ticket_saved` が `true` の場合は、`ticket_path` に保存先が表示されます。処理エラーがある場合は `processing_error` に内容が入ります。

## 生成物

### チケット

後続対応または記録が必要な問い合わせは、以下の形式で保存されます。

```text
tickets/{inquiry_id}.json
```

チケットには問い合わせ本文、分類、緊急度、ステータス、要約、推奨対応、返信案、処理エラー、作成日時が含まれます。

### ログ

すべての処理について、以下にJSON Lines形式で追記されます。

```text
logs/agent_log.jsonl
```

ログにはCLIに表示しない `reason`, `requires_reply`, `requires_ticket`, `reply_agent_called` も含まれます。

`tickets/` と `logs/` は実行時生成物です。問い合わせ本文や個人情報を含む可能性があるため、`.gitignore` でコミット対象外にしています。

## 判断値

`category`, `urgency`, `status` は許可値を固定しています。

`urgency`:

- `高`
- `中`
- `低`

`status`:

- `対応不要`
- `要確認`
- `未対応`

今回のエージェント処理では `対応済` は出力しません。エラー情報は `status` ではなく `processing_error` で扱います。

## 検証

標準の自動テストとLintは、OpenAI APIキーなしで実行できます。

```bash
uv run pytest
uv run ruff check .
```

CLI起動確認:

```bash
uv run python -m inquiry_agent --help
```

ライブAPIスモーク確認は、`OPENAI_API_KEY` を設定した環境で必要な場合だけ実行します。

```bash
uv run python -m inquiry_agent --file samples/repair_request.txt
uv run python -m inquiry_agent --file samples/sales_email.txt
uv run python -m inquiry_agent --file samples/ec_order_notification.txt
```

ライブ確認時は、CLI出力、`tickets/{inquiry_id}.json`、`logs/agent_log.jsonl` の `inquiry_id` と内容が一致していることを確認してください。

## 注意点

- 実問い合わせ本文、個人情報、秘密情報を含む生成物はコミットしないでください。
- `.env` には `OPENAI_API_KEY` などの秘密情報を入れるため、コミットしないでください。
- エージェントにはファイル保存、メール送信、外部更新などの副作用を持つtoolを付けない方針です。副作用はPython側の制御ロジックで実行します。
- 返信案は担当者が確認・修正して使う下書きです。修理可否、納期、費用、在庫状況などは断定しない方針です。
- 通常の自動テストはfake runnerでAgents SDK境界を置き換え、再現性を優先します。

## 関連ドキュメント

- [AGENTS.md](AGENTS.md): 開発者・エージェント向けの運用ガイド。
- [PLANS.md](PLANS.md): 実装計画、機能一覧、テスト観点、完了条件。
- [docs/spec.md](docs/spec.md): 仕様書。
- [docs/system_test_cases.md](docs/system_test_cases.md): システムテスト観点と主要ケース。
- [docs/integration_test_cases.md](docs/integration_test_cases.md): 結合テスト観点と主要ケース。
- [docs/user_test_report.md](docs/user_test_report.md): ユーザーテスト確認レポート。
