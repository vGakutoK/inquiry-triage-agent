# PLANS.md

このドキュメントは、小規模製造業向け問い合わせ一次対応エージェントの実装計画です。開発規約、検証コマンド、Git運用などの作業ルールは `AGENTS.md` に従います。

## 目的

小規模製造業に届く問い合わせメール本文をCLIから入力し、OpenAI Agents SDKを使って一次対応判断を行うPythonアプリケーションを作ります。

アプリケーションは問い合わせ内容の分類、緊急度判断、ステータス設定、要約、推奨対応、返信要否、チケット保存要否を判断します。返信が必要な場合のみ返信案を作成し、後続対応が必要な場合のみローカルJSONとしてチケットを保存します。

## 背景・文脈

この計画は `docs/spec.md` を元にしています。最初の実装では、ローカルで動作確認できる最小構成に絞ります。

2026-05-01時点で、初期のプロジェクト骨格と依存設定は整備済みです。リポジトリには `pyproject.toml`, `uv.lock`, `.env.example`, `.gitignore`, `inquiry_agent/`, `tests/`, `samples/` が存在し、以降の実装フェーズではこの骨格を壊さずに機能追加とテスト拡充を進めます。

OpenAI Agents SDKでは、Pythonの `Agent` / `Runner` とPydanticの `output_type` を使って構造化出力を扱う方針です。実装直前またはSDK更新時には、以下の公式ドキュメントを確認します。

- Agents SDK Quickstart: https://developers.openai.com/api/docs/guides/agents/quickstart
- Agent definitions / structured output: https://developers.openai.com/api/docs/guides/agents/define-agents
- Agents SDK results: https://developers.openai.com/api/docs/guides/agents/results
- 最新モデル情報: https://developers.openai.com/api/docs/guides/latest-model.md

最終確認日: 2026-05-01

## 現在の骨格・依存設定

2026-05-01時点のプロジェクト骨格は以下です。

- Python 3.12以上を前提とし、依存管理には `uv` を使う。
- 実行時依存は `openai-agents`, `pydantic`, `python-dotenv` とする。
- 開発時依存は `pytest`, `pytest-asyncio`, `ruff` とする。
- `pytest` は `tests/` を対象にし、APIキーなしで実行できるモック中心のテストにする。
- `ruff` は Python 3.12向けに設定し、標準的なエラー、import順、pyupgrade、bugbear 系の検出を行う。
- `.env.example` は `OPENAI_API_KEY=` と `INQUIRY_AGENT_MODEL=gpt-5.5` を含め、秘密情報の実値は含めない。
- `.gitignore` では `.env`, `.venv/`, cache類, `tickets/`, `logs/` を除外する。
- `samples/` にはCLI手動確認に使えるUTF-8の日本語サンプル本文を置く。代表ケースとして `repair_request.txt`, `sales_email.txt`, `ec_order_notification.txt` を用意する。

骨格・依存設定フェーズでは、以下の検証が成功していることを完了条件とします。

```bash
uv sync
uv run pytest
uv run ruff check .
uv run python -m inquiry_agent --help
```

このフェーズの受け入れでは、秘密情報を含む `.env` や実行時生成物の `tickets/`, `logs/` が差分に含まれていないことも確認します。

## 実装前プロダクト設計決定

2026-05-01時点の実装前検討では、v1はCLI、JSONチケット、JSON Linesログのみを対象とします。Web UIやTUIは作らず、デザイン方針はCLI出力とJSON成果物の情報設計として扱います。

採用した方針:

- CLI出力は固定順、明示ラベル、プレーンテキストにする。
- `None` 相当の値はCLIでは `null` と表示する。
- 色、絵文字、装飾罫線には依存しない。
- `category`, `urgency`, `status` はEnum値をそのまま表示し、表記ゆれを避ける。
- JSONチケットはUTF-8、`ensure_ascii=false` 相当、インデント付きで保存する。
- JSON Linesログは1問い合わせ1行で、CLI非表示の判断理由や制御フラグも保存する。

比較したがv1では採用しない方針:

- UI実装: 現行MVPの対象外とし、CLI/JSONの読みやすさとアクセシビリティを優先する。
- 画像入力や添付解析: 現行仕様の入力は問い合わせ本文のみのため、v1対象外とする。
- デザインツールMCPやコンポーネントライブラリMCP: UIがないため不要とする。

OpenAI Agents SDKについては、公式ドキュメントのQuickstart、Agent definitions、最新モデル情報を確認し、Pythonの `Agent` / `Runner` とPydanticの `output_type` を使う方針を採用します。

## 制約

- 入力は問い合わせメール本文のみとする。
- メール件名、送信者情報、受信日時、添付ファイル、顧客情報、注文情報、製品マスタ情報は扱わない。
- メール受信、実メール送信、外部チケット管理、外部ログ管理、顧客管理、在庫管理、受注管理、UIは対象外とする。
- 副作用のある処理はエージェントではなくPython側の制御ロジックで実行する。
- CLI表示は主要項目に限定し、判断理由や制御フラグはログに保存する。
- 通常の自動テストはOpenAI APIキーなしで再現できるモック中心にする。
- ライブAPI確認は任意の手動スモークとして通常テストから分離する。
- ログとチケットには最小構成として問い合わせ本文を保存するが、本番利用前にはマスキングや保存方針を再検討する。

## サンプル問い合わせ本文

CLI手動確認用のサンプル本文は、ライブ確認で使う代表3ケースに固定します。

- `samples/repair_request.txt`: 修理依頼。返信案と後続対応チケットが必要な問い合わせを確認する。
- `samples/sales_email.txt`: 営業メール。返信案もチケットも不要な問い合わせを確認する。
- `samples/ec_order_notification.txt`: EC関連通知。返信案は不要だが記録用チケットが必要な問い合わせを確認する。

サンプル本文には実在の個人情報、会社名、電話番号、メールアドレス、秘密情報を含めません。

## 機能一覧

### CLI入力

以下の2形式で問い合わせ本文を受け取ります。

```bash
python -m inquiry_agent --text "問い合わせ本文..."
python -m inquiry_agent --file samples/repair_request.txt
```

`--text` と `--file` は排他とします。両方指定、両方未指定、存在しないファイル、空本文はエラーとして扱います。

### inquiry_id発行

問い合わせごとに一意な `inquiry_id` を発行します。形式は以下に固定します。

```text
inq_YYYYMMDDHHMMSS_<uuid8>
```

同一の `inquiry_id` をCLI出力、チケット、ログで使います。

### 親エージェントによる一次判断

親エージェントは問い合わせ本文を読み、以下の項目を構造化データとして返します。

- `category`
- `urgency`
- `status`
- `summary`
- `recommended_action`
- `requires_reply`
- `requires_ticket`
- `reason`

`category`, `urgency`, `status` はEnumで許可値を固定します。

### 条件付き返信案作成

`requires_reply=true` の場合のみ返信案作成エージェントを呼び出します。返信案では以下を断定しません。

- 修理可否
- 納期
- 費用
- 在庫状況
- 社内確認が必要な事項

実際のメール送信は行いません。

### 条件付きチケット保存

`requires_ticket=true` の場合、以下にJSONファイルを保存します。

```text
tickets/{inquiry_id}.json
```

一次判断、返信案作成、チケット保存、ログ保存のいずれかでエラーが発生した場合は、`requires_ticket` に関係なく、確認用チケットの保存を可能な範囲で試みます。通常チケット保存後にログ保存エラーが発生した場合は、可能であれば同じ `tickets/{inquiry_id}.json` を再保存し、`processing_error` をチケットにも反映します。

### 全件JSON Linesログ

すべての問い合わせ処理について、以下に1問い合わせ1行のJSONオブジェクトを追記します。

```text
logs/agent_log.jsonl
```

ログにはCLIに表示しない `reason`, `requires_reply`, `requires_ticket`, `reply_agent_called` も含めます。

### エラー処理

エラーが発生しても、可能な限り以下を行います。

- `inquiry_id` を返す。
- `processing_error` にエラー内容を入れる。
- `logs/agent_log.jsonl` にログを残す。
- 問い合わせ本文と `inquiry_id` が取得できている場合は、確認用チケット保存を試みる。
- 通常チケット保存後に後続エラーが発生した場合は、可能な範囲で同じチケットを再保存し、最新の `processing_error` を反映する。

エラー情報は `status` には入れません。

### CLI出力

CLIには以下の主要項目のみを表示します。

- `inquiry_id`
- `category`
- `urgency`
- `status`
- `summary`
- `recommended_action`
- `reply_draft`
- `ticket_saved`
- `ticket_path`
- `processing_error`

## 仕様上の調整

`docs/spec.md` をそのまま実装するのではなく、最小構成として以下の調整を採用します。

- `status=対応不要` は原則 `requires_ticket=false` とする。
- `status=要確認` または `status=未対応` は原則 `requires_ticket=true` とする。
- EC自動通知など記録だけ必要なものは `要確認` に寄せる。
- エラー時は `requires_ticket` に関係なく確認用チケット保存を試みる。
- 確認用チケット保存の対象には、一次判断エラーだけでなく、返信案作成エラー、チケット保存エラー、ログ保存エラーも含める。
- `category`, `urgency`, `status` はPydanticモデルとEnumで固定する。
- `inquiry_id` は `inq_YYYYMMDDHHMMSS_<uuid8>` 形式にする。
- 親エージェントと返信案作成エージェントの2エージェント構成は維持する。

## 技術スタック

- Python 3.12
- OpenAI Agents SDK for Python
- Pydantic v2
- python-dotenv
- uv
- pytest
- pytest-asyncio
- ruff

既定モデルは `gpt-5.5` とし、環境変数 `INQUIRY_AGENT_MODEL` で上書き可能にします。

## 必要なソフトウェア / ライブラリ

必須:

- Python 3.12
- uv
- `openai-agents`
- `pydantic`
- `python-dotenv`
- `pytest`
- `pytest-asyncio`
- `ruff`

ライブ確認時のみ必要:

- `OPENAI_API_KEY`

## 開発環境の分離方針

- `.venv` をリポジトリ直下に作成する。
- 依存は `uv` で同期・固定する。
- リポジトリ直下の `.env` をCLI起動時に自動読み込みする。
- `.env` はコミットせず、共有用には `.env.example` を使う。
- 実行時生成物は `tickets/` と `logs/` に分離する。
- 自動テストでは `tickets/` と `logs/` の実ディレクトリではなく一時ディレクトリを使う。
- OpenAI API呼び出し境界をモック可能にし、APIキーなしで自動テストを実行できるようにする。
- ライブAPI確認は手動スモークとして扱い、通常の `pytest` には含めない。

## 親エージェント実行境界

2026-05-01時点で、親エージェント実行境界は `inquiry_agent/agents.py` に閉じ込める方針とします。

- `OpenAIAgentRunner` は `AgentRunner` Protocol を満たし、`process_inquiry()` から見えるインターフェースは `triage()` と `draft_reply()` に固定する。
- OpenAI Agents SDK の `Runner.run()` 呼び出しは注入可能な `run_agent` callable に切り出し、自動テストではfake runnerで置き換える。
- 親エージェントは `Agent(..., output_type=TriageDecision)` で構造化出力を返し、SDK結果の `final_output` は境界内で `TriageDecision.model_validate()` によって検証する。
- 不正なEnum、空白のみの必須テキスト、文字列などの曖昧なbool値は境界で検出し、例外は `process_inquiry()` 側の既存エラー処理に渡す。
- 親エージェントにはファイル保存、メール送信、外部更新などの副作用を持つtoolやhandoffを付けない。
- 公式ドキュメント確認日: 2026-05-01。

## テスト観点・レビュー観点

### CLI入力

テスト観点:

- `--text` で本文を入力できる。
- `--file` で本文を読み込める。
- `--text` と `--file` の同時指定でエラーになる。
- 入力なし、存在しないファイル、空本文でエラーになる。

レビュー観点:

- エラーメッセージが人間に分かりやすい。
- CLIに内部制御用の詳細情報を出しすぎていない。

### 一次判断

テスト観点:

- モックした親エージェントの構造化出力を正しく処理できる。
- category, urgency, status の許可値以外を検出できる。
- `requires_reply` と `requires_ticket` の値が後続処理に反映される。

レビュー観点:

- PydanticモデルとEnumで表記ゆれを防げている。
- プロンプトが分類、緊急度、ステータス、返信要否、チケット要否の制約を満たしている。

### 返信案作成

テスト観点:

- `requires_reply=true` の場合のみ返信案エージェントが呼ばれる。
- `requires_reply=false` の場合は `reply_draft=null` になる。
- 返信案エージェント失敗時に `processing_error` が残る。

レビュー観点:

- 修理可否、納期、費用、在庫状況を断定しない指示になっている。
- 実メール送信処理が混入していない。

### チケット保存

テスト観点:

- `requires_ticket=true` の場合に `tickets/{inquiry_id}.json` が保存される。
- `requires_ticket=false` の場合に通常チケットが保存されない。
- エラー時に確認用チケット保存を試みる。
- JSONに必要項目が含まれる。

レビュー観点:

- 保存先が固定されている。
- ファイル名に危険な文字が入らない。
- 本文保存のリスクがドキュメントに明記されている。

### ログ保存

テスト観点:

- 成功時も失敗時も `logs/agent_log.jsonl` に1行追記される。
- 複数問い合わせを処理した場合、同じ `agent_log.jsonl` に問い合わせ件数分の行が追記される。
- 問い合わせ本文に改行が含まれる場合でも、1問い合わせ1行のJSON Lines形式を維持する。
- JSON Linesとして読み取れる。
- CLI非表示の `reason`, `requires_reply`, `requires_ticket`, `reply_agent_called` が含まれる。

レビュー観点:

- ログ保存失敗時の扱いが無限例外にならない。
- 個人情報や機密情報の扱いに注意書きがある。

### エラー処理

テスト観点:

- 親エージェント失敗時に `processing_error` が残る。
- 返信案エージェント失敗時に可能な結果が保持される。
- チケット保存失敗時にログへエラーが残る。
- ログ保存失敗時もCLI結果が返る。

レビュー観点:

- 取得済みの `inquiry_id` や本文を失わない。
- エラーを `status` に混ぜていない。

## Done when

- CLIが `--text` と `--file` で実行できる。
- 問い合わせごとに `inquiry_id` が発行される。
- 親エージェントの判断結果が構造化データとして扱われる。
- `requires_reply=true` のときだけ返信案が作成される。
- `requires_ticket=true` のときだけ通常チケットが保存される。
- エラー時も可能な限りログと確認用チケットが残る。
- `logs/agent_log.jsonl` に全処理がJSON Linesで保存される。
- APIキーなしの自動テストが通る。
- `uv run ruff check .` が通る。
- 任意のライブスモーク手順がドキュメント化されている。

## 検証方法

標準の検証コマンド:

```bash
uv run pytest
uv run ruff check .
uv run python -m inquiry_agent --help
```

手動CLI確認:

```bash
python -m inquiry_agent --text "製品の修理をお願いしたいです。"
python -m inquiry_agent --file samples/repair_request.txt
python -m inquiry_agent --file samples/sales_email.txt
python -m inquiry_agent --file samples/ec_order_notification.txt
```

任意のライブスモーク確認は、OpenAI APIキーを使う手動確認として通常テストから分離します。新規スクリプトや `pytest` のlive markerは追加せず、既存CLIだけで再現できる手順にします。

実行前提:

- `uv sync` 済みである。
- `.env` または環境変数に `OPENAI_API_KEY` を設定している。
- 必要に応じて `.env` または環境変数で `INQUIRY_AGENT_MODEL=gpt-5.5` を設定している。
- 事前に `uv run pytest`, `uv run ruff check .`, `uv run python -m inquiry_agent --help` が成功している。
- ライブ確認で生成される `tickets/`, `logs/`, 秘密情報を含む `.env` はコミットしない。

ライブスモーク実行コマンド:

```bash
export OPENAI_API_KEY="sk-..."
uv run python -m inquiry_agent --file samples/repair_request.txt
uv run python -m inquiry_agent --file samples/sales_email.txt
uv run python -m inquiry_agent --file samples/ec_order_notification.txt
```

確認する代表3ケース:

- `samples/repair_request.txt`: 修理依頼。`reply_draft` が `null` ではなく、`ticket_saved: true` になり、`ticket_path` のチケットJSONが存在する。
- `samples/sales_email.txt`: 営業メール。`reply_draft: null`, `ticket_saved: false`, `ticket_path: null` になり、通常チケットが保存されない。
- `samples/ec_order_notification.txt`: EC関連通知。`reply_draft: null`, `ticket_saved: true` になり、`ticket_path` のチケットJSONが存在する。

各ケースのCLI出力では、少なくとも `category`, `urgency`, `status`, `reply_draft`, `ticket_saved`, `ticket_path`, `processing_error` を確認します。正常系では `processing_error: null` を期待します。

生成物確認:

- チケット保存ありのケースでは、CLIに表示された `tickets/{inquiry_id}.json` を開き、`inquiry_id`, `category`, `summary`, `recommended_action`, `reply_draft`, `processing_error` がCLI結果と矛盾しないことを確認する。
- `logs/agent_log.jsonl` に各ライブ実行分の行が追記され、各行がJSON Linesとして読めることを確認する。
- ログにはCLI非表示の `reason`, `requires_reply`, `requires_ticket`, `reply_agent_called` が含まれることを確認する。
- ログとチケットには問い合わせ本文が含まれるため、実在の個人情報、機密情報、秘密情報を含む本文では実行しない。

異常系の任意確認:

- `OPENAI_API_KEY` 未設定、無効なAPIキー、モデル権限不足の場合でも、CLIが処理結果を表示し、`processing_error` にエラー情報が入ることを確認する。
- エラー時も、可能な範囲で `inquiry_id`, `logs/agent_log.jsonl`, 確認用チケットが残ることを確認する。
- エラー情報が `status` に混入していないことを確認する。

境界値の任意確認:

```bash
uv run python -m inquiry_agent --text "修理希望"
uv run python -m inquiry_agent --file samples/repair_request.txt
```

- `--text` の短い本文でも処理できることを確認する。
- `--file` の改行を含む日本語本文が処理できることを確認する。
- 空本文、存在しないファイル、`--text` と `--file` の同時指定は既存CLIバリデーションと自動テストの対象であり、ライブスモークでは実API確認の対象外とする。

## 実装フェーズ

1. プロジェクト骨格を作成する。2026-05-01時点で完了済み。
   - `pyproject.toml`
   - `inquiry_agent/`
   - `tests/`
   - `samples/`

2. 構造化モデルを定義する。2026-05-01時点で実装済み。
   - category, urgency, status のEnum
   - 親エージェント判断結果
   - 返信案結果
   - CLI出力
   - ログとチケットの保存モデル
   - Python内部ではEnumを保持し、JSON/CLI出力では日本語のEnum値に変換する。
   - `inquiry_id` は `inq_YYYYMMDDHHMMSS_<uuid8>` 形式をPydanticで検証する。
   - 空白のみの主要テキストと、文字列などの曖昧なbool値をPydanticで拒否する。

3. Agents SDK呼び出し境界を実装する。2026-05-01時点で実装済み。
   - 親エージェント
   - 返信案作成エージェント
   - モック可能な実行インターフェース

4. 制御パイプラインを実装する。2026-05-01時点で実装済み。
   - `inquiry_id` 発行
   - 親エージェント実行
   - 条件付き返信案作成
   - 条件付きチケット保存
   - 全件ログ保存
   - エラー処理

5. CLIを実装する。2026-05-01時点で実装済み。
   - `--text`
   - `--file`
   - 排他バリデーション
   - 主要項目の標準出力

6. テストを追加する。2026-05-01時点で実装済み。
   - APIキーなしのユニットテスト
   - CLIテスト
   - 保存処理テスト
   - エラー処理テスト
   - 条件付き返信案作成について、`requires_reply=true/false` と `requires_ticket=true/false` の組み合わせをテスト済み。
   - 返信案の空白拒否、最小非空文字列、構造化出力インスタンス受け入れ、改行を含む本文が返信案プロンプトに保持されることをテスト済み。
   - ログ保存失敗時に既存チケットへ `processing_error` を反映して再保存することをテスト済み。
   - 代表3ケースのサンプル問い合わせ本文について、存在、UTF-8読み込み、空白のみでないこと、CLI入力境界で読めることをテスト済み。
   - 2026-05-01時点で `uv run pytest` は204件成功し、`uv run ruff check .` も成功している。

7. ドキュメントを更新する。2026-05-01時点で追加ドキュメント更新済み。
   - 実装後の実行方法
   - 任意ライブスモーク手順
   - 生成物と秘密情報の扱い
   - `docs/spec.md` に詳細設計、正常系・異常系・境界値を含む検証観点、コードと設計の整合性レビュー観点を追記済み。
   - 2026-05-01時点で `uv run pytest` は204件成功、`uv run ruff check .` は成功、`uv run python -m inquiry_agent --help` は成功している。
