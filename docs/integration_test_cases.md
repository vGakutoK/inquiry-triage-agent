# 結合テスト観点と主要ケース

このドキュメントは、実装済み機能の連携を人間がレビューできるように整理したものです。自動結合テストはOpenAI APIを呼ばず、fake runnerでAgents SDK境界を置き換えて再現性を確保します。

## 対象境界

| 境界 | 確認する連携 |
| --- | --- |
| CLI入力 | `--text` と `--file` から問い合わせ本文が読み込まれ、空でない本文だけが処理に渡ること |
| 環境読込 | CLI実行時に `.env` 読込処理を通ってから問い合わせ処理に進むこと |
| パイプライン | `inquiry_id` 発行、一次判断、条件付き返信案作成、条件付きチケット保存、全件ログ保存が同じ結果に紐づくこと |
| AgentRunner境界 | 親エージェント判断結果が構造化データとして後続処理へ渡り、返信案作成が `requires_reply` に従うこと |
| Storage | 通常チケット、確認用チケット、JSON Linesログが期待する場所と形式で保存されること |
| CLI出力 | CLIに主要項目だけが固定順で表示され、チケットやログと `inquiry_id` が一致すること |

## 対象外

- 実OpenAI APIを使うライブ確認。
- 実メール送信、メール受信、添付ファイル解析。
- 外部チケット管理、外部ログ管理、顧客管理、在庫管理、受注管理との連携。
- UIや画面操作。

ライブAPI確認は通常テストとは分離し、`PLANS.md` の手動スモーク手順で扱います。

## 主要テストケース

| ケース | 入力 | fake一次判断 | 期待結果 |
| --- | --- | --- | --- |
| 修理依頼 | `--text` | `requires_reply=true`, `requires_ticket=true` | 返信案がCLIに表示され、`tickets/{inquiry_id}.json` が作成される。ログは1行追記され、CLI、チケット、ログの `inquiry_id` が一致する。 |
| 営業メール | `--file` | `requires_reply=false`, `requires_ticket=false` | `reply_draft: null`, `ticket_saved: false`, `ticket_path: null`。通常チケットは作成されない。ログには `reason`, `requires_reply`, `requires_ticket`, `reply_agent_called=false` が残る。 |
| EC通知 | `--file` | `requires_reply=false`, `requires_ticket=true` | 返信案作成エージェントは呼ばれない。チケットは作成され、チケット内の `reply_draft` は `null`。 |
| 連続実行 | 同じ作業ディレクトリで2件 | 1件目はチケットあり、2件目はチケットなし | `logs/agent_log.jsonl` が2行になり、各行がJSONとして読める。問い合わせごとの `inquiry_id` は重複しない。 |
| 親エージェント失敗 | `--text` | triageで例外 | CLI終了コードは1。`processing_error` がCLI、ログ、確認用チケットに残り、`status` にエラー文字列は入らない。 |

## レビュー観点

- 自動結合テストは `tmp_path` を作業ディレクトリにしており、実リポジトリ直下の `tickets/` と `logs/` を汚さない。
- fake runnerはOpenAI APIキーを必要とせず、通常の `uv run pytest` で再現できる。
- 期待値はCLIだけでなく、保存されたJSONチケットとJSON Linesログまで確認する。
- エラー情報は `processing_error` に残し、`status` には混入させない。
