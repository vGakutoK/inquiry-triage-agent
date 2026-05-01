# ユーザーテスト確認レポート

確認日: 2026-05-01

## 想定ユーザー

- 小規模製造業の問い合わせ一次対応担当者。
- CLIから問い合わせ本文またはサンプルファイルを入力し、一次判断結果を確認する。
- 必要に応じて、生成されたチケットJSONとJSON Linesログを確認する。

## 主要操作シナリオ

| ID | シナリオ | 入力 | 期待するユーザー体験 |
| --- | --- | --- | --- |
| UT-001 | 修理依頼を確認する | `samples/repair_request.txt` | 返信案が表示され、後続対応チケットが保存される。緊急度は高く、未対応として扱われる。 |
| UT-002 | 営業メールを確認する | `samples/sales_email.txt` | 返信案もチケットも作成されず、対応不要として確認できる。 |
| UT-003 | EC注文通知を確認する | `samples/ec_order_notification.txt` | 返信案は作成されず、記録用チケットが保存される。 |
| UT-004 | CLI入力方法を確認する | `--text`, `--file` | 本文直接入力とUTF-8ファイル入力が使える。入力不備は分かりやすく失敗する。 |
| UT-005 | 成果物を確認する | `tickets/`, `logs/agent_log.jsonl` | CLI、チケット、ログの `inquiry_id` が一致し、全件ログが残る。 |

## 確認観点

- CLI出力は `inquiry_id`, `category`, `urgency`, `status`, `summary`,
  `recommended_action`, `reply_draft`, `ticket_saved`, `ticket_path`,
  `processing_error` の順で確認できる。
- `requires_reply=true` の場合のみ返信案が作成される。
- `requires_ticket=true` の場合のみ通常チケットが保存される。
- 営業メール、迷惑メール、ニュースレターは原則として返信案もチケットも作成しない。
- EC自動通知で記録や社内確認だけが必要なものは、返信案なし、記録用チケットありとする。
- ログにはCLI非表示の `reason`, `requires_reply`, `requires_ticket`,
  `reply_agent_called` が残る。
- 正常ケースでは `processing_error: null` になる。
- 返信案では修理可否、納期、費用、在庫状況を断定しない。
- 実問い合わせ、個人情報、秘密情報を含む本文では実行しない。

## テスト手順

事前検証:

```bash
uv run pytest
uv run ruff check .
uv run python -m inquiry_agent --help
```

ライブAPIスモーク:

```bash
uv run python -m inquiry_agent --file samples/repair_request.txt
uv run python -m inquiry_agent --file samples/sales_email.txt
uv run python -m inquiry_agent --file samples/ec_order_notification.txt
```

ライブAPI確認では、`.env` 読み込み後に `OPENAI_API_KEY` が設定済みであることだけを確認し、値は表示していない。

## APIなし確認結果

| コマンド | 結果 | メモ |
| --- | --- | --- |
| `uv run pytest` | PASS | 223 tests passed。CLI、pipeline、storage、system/integration境界を含む。 |
| `uv run ruff check .` | PASS | All checks passed。 |
| `uv run python -m inquiry_agent --help` | PASS | `--text` と `--file` の排他入力が表示される。 |

補足:

- 最初の `--help` 確認は、サンドボックス内で `~/.cache/uv` の一時ファイル作成に失敗したため再実行した。
- 権限許可後のヘルプ表示は正常で、アプリケーション側の問題ではなかった。

## ライブAPI確認結果

### 初回実行

| ID | 入力 | inquiry_id | 結果 | 判定 |
| --- | --- | --- | --- | --- |
| UT-001 | 修理依頼 | `inq_20260501142126_64062b2c` | `category=修理依頼`, `urgency=中`, `status=未対応`, 返信案あり, チケットあり | 要修正 |
| UT-002 | 営業メール | `inq_20260501142216_5cfd4980` | `category=営業メール`, `urgency=低`, `status=対応不要`, 返信案なし, チケットなし | PASS |
| UT-003 | EC注文通知 | `inq_20260501142246_88d1e893` | `category=EC関連通知`, `urgency=中`, `status=未対応`, 返信案なし, チケットあり | 要修正 |

初回実行では、返信案作成、チケット保存、ログ保存の制御は期待通り動作した。一方で、修理依頼とEC注文通知の緊急度・ステータスが `PLANS.md` の代表ケースに十分寄っていなかった。

### 修正後実行

| ID | 入力 | inquiry_id | 結果 | 判定 |
| --- | --- | --- | --- | --- |
| UT-001 | 修理依頼 | `inq_20260501142427_3b410d60` | `category=修理依頼`, `urgency=高`, `status=未対応`, 返信案あり, チケットあり | PASS |
| UT-002 | 営業メール | `inq_20260501142452_d573ed46` | `category=営業メール`, `urgency=低`, `status=対応不要`, 返信案なし, チケットなし | PASS |
| UT-003 | EC注文通知 | `inq_20260501142505_cd510afb` | `category=EC関連通知`, `urgency=低`, `status=要確認`, 返信案なし, チケットあり | PASS |

生成物の整合性:

| inquiry_id | ログ | チケット | reply_agent_called | processing_error |
| --- | --- | --- | --- | --- |
| `inq_20260501142427_3b410d60` | あり | あり、ID一致 | `true` | `null` |
| `inq_20260501142452_d573ed46` | あり | なし | `false` | `null` |
| `inq_20260501142505_cd510afb` | あり | あり、ID一致 | `false` | `null` |

修理依頼の返信案は、修理受付の可否や手続きは確認後に案内する表現であり、修理可否、納期、費用を断定していない。

## 発見した問題

| ID | 問題 | 影響 |
| --- | --- | --- |
| BUG-001 | ライブAPIで修理依頼の `urgency` が `中` になった。 | 仕様では修理依頼は原則 `高` のため、担当者の優先度判断が弱く見える。 |
| BUG-002 | ライブAPIでEC注文通知の `urgency/status` が `中/未対応` になった。 | 記録・確認用の自動通知としては `低/要確認` に寄せる方針とずれる。 |

## 修正内容

- `inquiry_agent/agents.py` の一次判断エージェント指示に、代表ケースごとの判断基準を追加した。
- 追加した基準:
  - 修理依頼、購入依頼、不具合・クレーム、緊急対応依頼は原則 `urgency=高`, `status=未対応`, `requires_reply=true`, `requires_ticket=true`。
  - EC購入完了通知や発送通知などの自動通知は、返信不要。記録や社内確認だけが必要な場合は `urgency=低`, `status=要確認`, `requires_ticket=true`。
  - 営業メール、迷惑メール、ニュースレター、明らかな対応不要通知は `urgency=低`, `status=対応不要`, `requires_reply=false`, `requires_ticket=false`。

## 再確認結果

修正後に以下を確認した。

| コマンド | 結果 |
| --- | --- |
| `uv run pytest tests/test_agents.py` | PASS: 126 passed |
| `uv run ruff check inquiry_agent/agents.py` | PASS |
| 修理依頼ライブAPIスモーク | PASS |
| 営業メールライブAPIスモーク | PASS |
| EC注文通知ライブAPIスモーク | PASS |
| チケット・ログ整合性確認 | PASS |
| `uv run pytest` | PASS: 223 passed |
| `uv run ruff check .` | PASS |

実行時生成物の `tickets/` と `logs/` は確認に使用したが、`.gitignore` によりコミット対象外。
