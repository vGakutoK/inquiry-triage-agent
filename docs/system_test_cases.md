# システムテスト観点と主要ケース

このドキュメントは、`PLANS.md` の要件全体をCLI利用者から見たシステムテストとして整理したものです。自動テストはOpenAI APIを呼ばず、fake runnerでAgents SDK境界を置き換えて再現性を確保します。

## テスト方針

- CLI境界の `async_main()` から実行し、CLI出力、チケットJSON、JSON Linesログを一体で確認する。
- `tickets/` と `logs/` は `tmp_path` 配下に作成し、リポジトリ直下の実行時生成物を汚さない。
- 通常の自動テストでは `OPENAI_API_KEY` を使わない。
- ライブAPI確認は任意の手動スモークとして扱い、`PLANS.md` の手順で確認する。
- エラー情報は `processing_error` に残し、`status` には混入させない。

## 主要テストケース

| テストID | PLANS.md上の対応要件 | 入力条件 | fake一次判断 | 期待CLI出力 | 期待チケット | 期待ログ | エラー時期待 | 区分 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ST-001 | `--text`入力、ID発行、構造化判断、条件付き返信案、条件付きチケット、全件ログ | `--text "修理をお願いしたいです。"` | `category=修理依頼`, `urgency=高`, `status=未対応`, `requires_reply=true`, `requires_ticket=true` | `reply_draft` が非null、`ticket_saved: true`, `processing_error: null` | `tickets/{inquiry_id}.json` が作成され、CLIと同じ `inquiry_id`, `reply_draft` を含む | 1行追記され、`reason`, `requires_reply=true`, `requires_ticket=true`, `reply_agent_called=true` を含む | 対象外 | 自動 |
| ST-002 | `--file`入力、返信不要、チケット不要、全件ログ | `--file sales_email.txt` | `category=営業メール`, `urgency=低`, `status=対応不要`, `requires_reply=false`, `requires_ticket=false` | `reply_draft: null`, `ticket_saved: false`, `ticket_path: null` | 通常チケットは作成されない | 1行追記され、`reply_agent_called=false` と制御フラグを含む | 対象外 | 自動 |
| ST-003 | `--file`入力、返信不要、記録用チケット | `--file ec_order_notification.txt` | `category=EC関連通知`, `urgency=低`, `status=要確認`, `requires_reply=false`, `requires_ticket=true` | `reply_draft: null`, `ticket_saved: true` | チケット内の `reply_draft` は `null` | `requires_reply=false`, `requires_ticket=true`, `reply_agent_called=false` | 対象外 | 自動 |
| ST-004 | 複数問い合わせ、ID一意性、JSON Lines追記 | 同じ作業ディレクトリで2件連続実行 | 1件目はチケットあり、2件目はチケットなし | 2件とも正常終了し、`inquiry_id` が異なる | 1件目のみ通常チケットが保存される | `agent_log.jsonl` が2行になり、各行がJSONとして読める | 対象外 | 自動 |
| ST-005 | CLI入力バリデーション | 入力なし、`--text` と `--file` 同時指定、存在しないファイル、空本文、空ファイル | 処理本体へ進まない | 人間に分かるエラーメッセージで終了 | 作成されない | 作成されない | `SystemExit` で終了し、runnerは呼ばれない | 自動 |
| ST-006 | 親エージェント失敗時のエラー処理、確認用チケット | triageで例外 | 例外を送出 | 終了コード1、`status: null`, `processing_error` が表示される | 確認用チケットが保存され、`processing_error` を含む | 1行追記され、`status=null`, `processing_error` を含む | `status` にエラー文字列を入れない | 自動 |
| ST-007 | 返信案作成失敗時のエラー処理 | `requires_reply=true` で draft reply が例外 | 一次判断は成功、返信案作成で例外 | 終了コード1、一次判断結果は表示され、`reply_draft: null` | 通常または確認用チケットに `processing_error` を反映する | `reply_agent_called=true`, `processing_error` を含む | 一次判断結果を失わない | 自動 |
| ST-008 | チケット保存失敗時のエラー処理 | チケット保存で例外 | `requires_ticket=true` | 終了コード1、`ticket_saved: false`, `ticket_path: null` | 保存されない | `ticket_saved=false`, `processing_error` を含む | 例外を外へ漏らさない | 自動 |
| ST-009 | ログ保存失敗時のエラー処理、通常チケット再保存 | ログ保存で例外 | `requires_ticket=true` | 終了コード1、CLI結果は返る | 既存チケットへ `processing_error` を再反映する | ログ保存失敗のため作成されない | 例外を外へ漏らさない | 自動 |
| ST-010 | 改行を含む本文、JSON Lines形式維持 | 複数行本文を含む `--file` | `requires_reply=false`, `requires_ticket=false` | 正常終了 | 通常チケットは作成されない | 1問い合わせ1行で保存され、JSONとして読める | 対象外 | 自動 |

## 手動ライブスモーク

ライブAPI確認は、`OPENAI_API_KEY` を設定した環境で必要な場合だけ実施します。通常の `pytest` には含めません。

```bash
uv run python -m inquiry_agent --file samples/repair_request.txt
uv run python -m inquiry_agent --file samples/sales_email.txt
uv run python -m inquiry_agent --file samples/ec_order_notification.txt
```

確認時は、CLI出力、`tickets/{inquiry_id}.json`、`logs/agent_log.jsonl` の整合性を確認します。サンプル以外の実問い合わせや個人情報を含む本文では実行しません。

## 標準検証コマンド

```bash
uv run pytest
uv run ruff check .
uv run python -m inquiry_agent --help
```
