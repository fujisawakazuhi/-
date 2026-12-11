# 為替レート比較ページ：データの構成と、みずほレートの手動更新手順（ルーティン用）

このディレクトリの `rates.json` は、GitHub Actions（`.github/workflows/fetch-rates.yml`）が
平日 10:23〜16:53（日本時間）に1日6回自動更新している（GitHubの混雑で数時間遅れることがある）。
取得元はみずほ・三菱UFJ（MURC）・三井住友・SBIレミット・Wise。

ただし**みずほ銀行はデータセンターIPからのアクセスを遮断しているため、Actionsでは取得できない
ことが多い**。みずほの値が古いままのときは、この手順に従って更新する（Claudeルーティンまたは手動）。

## データの構成

- `rates.json` … 最新値。`banks.<機関>` = `{"rates": {...}, "fetched": "取得時刻", "asof": "レートの基準日"}`。
  - 機関キー: `mizuho` / `mufg` / `smbc` / `sbi` / `wise`
  - 値は **すべて「1通貨あたりの円」**（表示側でKRW・VND・IDRを100倍して見せる）
  - `tts`/`ttb`（銀行）、`ref`（単一値の参考相場）、`is_ref`（売買とも参考相場）、`ttb_is_ref`（TTBのみ参考）
  - SBIレミットは `tts`（送金時の適用レート）。Wiseは `mid`（中値）と `tts`（中値＋変動手数料のTTS相当）、`fee_pct`・`fee_flat`
- `history/YYYY.json` … 日次履歴（基準日ごとの最終値。1日1行のJSON）。`history/index.json` は年の一覧。
- `history.csv` … 履歴の全期間CSV（日付×通貨の横持ち、**表示単位の円**）。Googleスプレッドシートへの
  日次転記（Claudeの定期タスク）もこのCSVを元にしている。
- 履歴は `scripts/fetch_rates.py` が rates.json の各機関の `asof` を見て自動更新する。

## みずほの手動更新ルール

1. 情報源：みずほ銀行の公表する対顧客外国為替相場（TTS/TTB）。
   https://www.mizuhobank.co.jp/market/index.html （またはそこからたどれる相場一覧）。
   **公式ページで実際に確認できた値のみ**を書くこと。確認できなければ既存値を変更しない
   （古い値は fetched / asof の日付から古さが分かるので、そのままで良い）。
2. 対象通貨：USD / EUR / GBP / CNY / TWD / KRW / VND / IDR / PHP のうち、みずほが公表しているもの。
3. **値はすべて「1通貨あたりの円」で記録する**。みずほの公表表でウォン・ドン・ルピアが
   「100通貨あたり」で示されている場合は **100で割ってから** 書く。
   - 妥当レンジの目安（これを外れたら単位間違いを疑う）:
     USD 60〜400 / EUR 80〜400 / GBP 100〜500 / CNY 10〜60 / TWD 2〜15 /
     KRW 0.03〜0.4 / VND 0.002〜0.02 / IDR 0.004〜0.025 / PHP 1.2〜5
   - TTS > TTB になっているはず（逆なら取り違え）。
4. `rates.json` の `banks.mizuho` **だけ**を編集する。他の機関・`updated`・`currencies`
   には触れない。形式:
   ```json
   "mizuho": {
    "rates": {
     "USD": {"tts": 163.05, "ttb": 161.05},
     "EUR": {"tts": 186.50, "ttb": 183.50}
    },
    "fetched": "YYYY-MM-DD HH:MM",
    "asof": "YYYY-MM-DD"
   }
   ```
   `fetched` は取得時刻（日本時間）、`asof` は**そのレートの公表日**（履歴はこの日付で記録される）。
5. 編集後は main ブランチにコミット＆プッシュする（GitHub Pagesが自動で再デプロイする）。
   コミットメッセージ例: `Update Mizuho FX rates (manual/routine)`

## 注意

- Actions側のスクリプト（`scripts/fetch_rates.py`）は「取得に失敗したソースの前回値を
  維持する」ため、ここで書いたみずほの値はActionsの自動更新後も消えない。
  次回のActions実行時に、`asof` の日付で `history/` にも記録される（直近7日以内のみ）。
- レートが確認できない日（祝日・障害など）は何もしない。誤った値を書くより
  古い値のままの方が安全。
