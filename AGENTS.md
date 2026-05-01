# AGENTS.md

このドキュメントは、このリポジトリで作業する開発者およびエージェント向けの運用ガイドです。問い合わせ一次対応エージェントとして「何を作るか」は `PLANS.md` にまとめ、このファイルでは「どう開発するか」を定義します。

## リポジトリ構成

リポジトリは以下の構成を基本とします。

```text
.
├── AGENTS.md
├── PLANS.md
├── pyproject.toml
├── docs/
│   └── spec.md
├── inquiry_agent/
│   ├── __init__.py
│   ├── __main__.py
│   ├── agents.py
│   ├── models.py
│   ├── pipeline.py
│   └── storage.py
├── samples/
│   └── repair_request.txt
├── tests/
├── tickets/
└── logs/
```

- `docs/`: 仕様書や補足設計を置く。
- `inquiry_agent/`: Pythonアプリケーション本体を置く予定のディレクトリ。
- `tests/`: 自動テストを置く予定のディレクトリ。
- `samples/`: CLI手動確認用のサンプル問い合わせ本文を置く予定のディレクトリ。
- `tickets/`: 実行時に生成されるチケットJSONの保存先。
- `logs/`: 実行時に生成されるJSON Linesログの保存先。

`tickets/` と `logs/` は実行時生成物として扱い、原則としてコミットしません。

## プロジェクトの実行方法

実装後は、リポジトリルートから以下の形式でCLIを実行します。

```bash
python -m inquiry_agent --text "問い合わせ本文..."
python -m inquiry_agent --file samples/repair_request.txt
```

OpenAI APIを使ったライブ実行では、事前に `OPENAI_API_KEY` を設定します。

```bash
export OPENAI_API_KEY="sk-..."
python -m inquiry_agent --text "修理について相談したいです。"
```

リポジトリ直下の `.env` もCLI起動時に自動読み込みします。`.env.example` を参考にし、秘密情報を含む `.env` はコミットしません。

```bash
OPENAI_API_KEY="sk-..."
INQUIRY_AGENT_MODEL="gpt-5.5"
```

モデルは既定で `gpt-5.5` を想定し、必要に応じて `INQUIRY_AGENT_MODEL` で上書きできる設計にします。

```bash
export INQUIRY_AGENT_MODEL="gpt-5.5"
```

## ビルド、テスト、Lint

依存管理には `uv` を使います。実装後の標準コマンドは以下です。

```bash
uv sync
uv run pytest
uv run ruff check .
```

通常の自動テストはOpenAI APIキーなしで再現できるモック中心にします。実APIを使うライブ確認は、通常テストとは分離した任意の手動スモーク確認として扱います。

## 初期セットアップ

プロジェクト作業環境の初期セットアップは、リポジトリルートで以下を実行します。

```bash
uv sync
cp .env.example .env
```

`.env` には必要に応じて `OPENAI_API_KEY` と `INQUIRY_AGENT_MODEL` を設定します。`.env` がすでに存在する場合は上書きせず、中身を確認して不足する項目だけ追加します。

依存関係とCLI起動確認は以下で行います。

```bash
uv run pytest
uv run ruff check .
uv run python -m inquiry_agent --help
```

実APIを使ったライブスモーク確認は、`OPENAI_API_KEY` を設定したうえで必要なときだけ実行します。

## 開発上の規約

- Python 3.12を前提にする。
- 構造化データにはPydantic v2を使う。
- エージェント実装にはOpenAI Agents SDK for Pythonを使う。
- `.env` 読み込みには python-dotenv を使い、既存の環境変数を上書きしない。
- 親エージェントの判断結果は自由文ではなく、PydanticモデルとEnumで扱う。
- category, urgency, status は許可値を固定し、表記ゆれを避ける。
- 副作用のある処理はエージェントの自由判断に任せず、Python側の制御ロジックで実行する。
- チケット保存、ログ保存、CLI出力はテストしやすい関数やクラスに分ける。
- APIキー、個人情報、実問い合わせ本文を含む生成物はコミットしない。

## プルリクエスト時の期待事項

PRでは以下を明記します。

- 変更概要
- 対象範囲と対象外
- 実行した検証コマンドと結果
- ログやチケット生成への影響
- 既知の残課題
- OpenAI公式ドキュメントなど外部仕様を確認した場合は、そのURLと確認日

PR前には少なくとも以下を実行します。

```bash
uv run pytest
uv run ruff check .
```

## 制約事項と禁止事項

今回の最小構成では以下を実装しません。

- メール受信処理
- 実際のメール送信処理
- 添付ファイル解析
- 外部チケット管理システム連携
- 外部ログ管理サービス連携
- 顧客管理システム連携
- 在庫管理システム連携
- 受注管理システム連携
- UI
- チケット検索
- ステータス手動更新
- 評価設計および評価実装

禁止事項は以下です。

- エージェントにファイル保存、メール送信、外部更新などの副作用を自由実行させない。
- `status` にエラー情報を入れない。エラーは `processing_error` で扱う。
- 今回のエージェント処理で `対応済` を出力しない。
- `OPENAI_API_KEY` やその他の秘密情報をコミットしない。
- 個人情報や機密情報を含む `tickets/` や `logs/` の生成物を不用意にコミットしない。

## 完了条件と検証方法

実装フェーズの完了条件は以下です。

- `--text` と `--file` でCLI入力できる。
- 問い合わせごとに `inquiry_id` が発行される。
- 親エージェントの判断結果が構造化データとして扱われる。
- `requires_reply=true` の場合のみ返信案が作成される。
- `requires_ticket=true` の場合のみ通常チケットが保存される。
- 全問い合わせ処理について `logs/agent_log.jsonl` にJSON Linesログが残る。
- エラー時も可能な限り `inquiry_id`, `processing_error`, ログ、確認用チケットが残る。
- `uv run pytest` と `uv run ruff check .` が通る。
- 任意のライブスモーク確認手順がドキュメント化されている。

検証方法は以下です。

```bash
uv run pytest
uv run ruff check .
python -m inquiry_agent --text "問い合わせ本文..."
python -m inquiry_agent --file samples/repair_request.txt
```

ライブ確認は `OPENAI_API_KEY` を設定した環境で、修理依頼、営業メール、EC通知の代表ケースを使って手動で行います。

## ドキュメント整備の方針

- 開発規約、実行方法、検証方法、Git運用は `AGENTS.md` に集約する。
- 実装計画、機能一覧、制約、テスト観点、完了条件は `PLANS.md` にまとめる。
- 仕様変更は `docs/spec.md` または `PLANS.md` に反映する。
- 実装に合わせてコマンドやディレクトリ構成が変わった場合は、同じPRで関連ドキュメントを更新する。
- OpenAI Agents SDKなど頻繁に更新される外部仕様に依存する内容は、公式ドキュメントURLと確認日を残す。

## Git / ブランチ運用方針

この作業ディレクトリは現時点でGitリポジトリとして初期化されていない可能性があります。Git運用を開始する場合は、以下の方針を標準とします。

- 変更のまとまりごとにブランチを作成する。
- 各フェーズの節目でコミットする。
- 実行時生成物や秘密情報をコミットしない。
- PR前に `uv run pytest` と `uv run ruff check .` を実行する。
- ドキュメントのみの変更でも、意図と影響範囲が分かるコミットメッセージにする。

ブランチ名の例:

```text
docs/initial-planning
feat/cli-entrypoint
feat/agent-structured-output
test/error-handling
```

コミットの節目の例:

```text
docs: add project agent guide and implementation plan
feat: add cli entrypoint
feat: add triage agent structured output
test: cover ticket and log persistence
```
