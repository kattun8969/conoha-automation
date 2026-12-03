# ConoHa共通運用基盤

既存の監視とステージ用の `health.sh`、`stage.sh`、`poll.sh` を維持する。`conoha-release.sh` を追加のランチャーとして使用する。最初は trunkroom のみを動かす。

## 初回のトランクルーム入稿

1. ConoHaにログインし、レビューしたリリースの `conoha-release.sh` を `~/automation-common/bin/conoha-release.sh` に実行可能モードで設置する。指定したリリースの**完全なGit SHA**を `~/trunkroom-system/config/common-release.sha` に1行で記入する。サイトの個別ディレクトリと設定は上書きしない。
2. `~/trunkroom-system/config/common-runtime.json` を権限600で作る。GA4のプロパティIDと、WordPressの既存ユーザーIDを設定する。`wp_user_id` には投稿・メディア登録・Gutenbergの固定マークアップを保存できる権限を持つサイト内ユーザーを指定する。
3. `sync`、`check` の順に実行し、API別に成功を確認する。`check` は接続確認のみ。サービスアカウントへの共有に加え、Drive API、Sheets API、Search Console API、Analytics Data APIをGoogle Cloud側で有効にする。
4. `init-sheet` を実行する。共通管理シートに専用タブ `ConoHa v1 trunkroom` を追加する。既存トランクルーム管理シートへのアクセスは `check` の読み取り検証に限定する。
5. 下記の入稿パッケージを作り、サイトと対応するDriveフォルダにアップロードする。`ingest` を1回実行し、出力の件数、専用タブの `draft` と投稿ID、WordPressのPC・スマホプレビューを確認する。同じDriveファイルで2回目の実行が0件になることを確認する。
6. `report` を1回実行し、期間とクリック・表示・セッションを専用タブで確認する。初回が通ったサイトだけ同じコミットの `install-common-cron.sh` にサイト名を指定して実行する。

設定例

```json
{
  "mode": "active",
  "gsc_property": "sc-domain:trunkroom-navi.click",
  "ga4_property": "REPLACE_WITH_GA4_PROPERTY_ID",
  "wp_user_id": 0,
  "batch_limit": 1,
  "publish_enabled": false,
  "github_reports": false
}
```

```sh
launcher="$HOME/automation-common/bin/conoha-release.sh"
"$launcher" trunkroom sync
"$launcher" trunkroom run check
"$launcher" trunkroom run init-sheet
"$launcher" trunkroom run ingest
"$launcher" trunkroom run report
```

実行結果は `~/automation-common/logs/common-trunkroom-YYYY-MM-DD.log`。入稿の検証が終わるまで公開フラグを有効にしない。手動の公開承認後、`publish_enabled` を true にし、シートに記録されたパッケージSHAに対し `run publish --sha <SHA256>` を実行する。これは登録した下書きのタイトル・slug・本文・アイキャッチが読み戻し時点の値と一致する場合のみ公開する。cronは公開を起動しない。

## 原稿・画像

入力はGutenberg本文とWebP。記事の調査・執筆や画像作成は入稿処理の外で行う。トランクルームでは最新版原稿見本の固定ブロックと広告を保持した本文を使う。画像URLは本文の `images/画像名.webp` で参照するか `asset://画像名.webp` として指定する。サイトとスラッグ、本文・各画像のSHA、アイキャッチをmanifestに記録する。

```sh
python3 pack_article.py trunkroom hasune-trunkroom '蓮根駅周辺のトランクルーム4選' \
  hasune-wordpress.html images hasune.ready.zip --featured hasune-eyecatch.webp
```

対象Driveフォルダへの `.ready.zip` の配置は下書き登録の指示になる。アップロード権限は運用担当者に限定する。未承認の原稿は別フォルダで管理する。公開記事、固定ページ、他の下書きとslugが衝突した場合は更新せず停止する。処理失敗時は対象ZIPを修正前に隔離し、既存下書きと照合する。Sheets更新だけが失敗した場合は同じZIPで再実行すると、同じWP投稿を検証して同じ行を完了させる。メディア登録開始後にエラーになった場合、ハッシュ名のメディアが残ることがある。

## トランクルームのGitHub入稿

通常チャットからの登録手順とマニフェスト仕様は、[trunkroom-growthのREADME](https://github.com/kattun8969/trunkroom-growth#githubからの下書き入稿)を参照。入稿元は非公開の `kattun8969/trunkroom-growth` の `trunkroom-intake` ブランチ。

ConoHaの `~/trunkroom-system/config/github-intake.token` に対象リポジトリだけを選んだFine-grainedトークンを権限600で置く。権限は Contents: Read-only。ファイルを設置すると次の入稿実行からGitHubを読み、無い場合はDrive入稿を使う。既存のcronが毎時12分・42分に入稿を実行する。

```bash
launcher="$HOME/automation-common/bin/conoha-release.sh"
"$launcher" trunkroom run check
"$launcher" trunkroom run ingest --github-inbox-id <入稿ID>
```

`check` に `github_intake: ok` が出ればブランチを読み取れている。同じ入稿IDを再実行し、初回の投稿IDと専用タブの `draft`、再実行の0件を確認する。手動指定はその入稿IDだけを処理する。通常実行時は既存のバッチ枠でDriveを先に処理する。同じGitHub原稿は同じZIPハッシュになるため再登録されない。別のパッケージが既存slugを使った場合は既存投稿を保護するため `slug_conflict` になる。GitHub原稿のエラーはログの `github_errors` に入稿IDとエラー種別を出す。認証エラーも日次ログで確認する。

## 3サイトの運用

`trunkroom`、`mynewgear`、`minna` ごとに、非公開の `config`、`common-runtime-state`、`common-releases` を利用する。GA4プロパティとWordPressユーザーは各サイトの値を指定する。GSCのドメインプロパティを共有していない場合は、同じドメインのHTTPS URLプレフィックスを指定する。

- `off` ですべての定期処理を停止、`monitor` で集計のみ、`active` で集計と下書き入稿を再開する。既存共通のPAUSEファイルも尊重する。
- バージョン更新では対象サイトのローカルSHAだけを変更する。cronで新しい版を取得し、テストとPHP構文チェック後にアクティブ版を切り替える。取得・テスト失敗時は元の版が残る。`rollback` では直前版に切り戻し、次のcronでも戻した版を使用する。初回版には切り戻し先がない。切り戻しの対象はコードと依存で、すでに保存された記事やシート行は維持する。
- ソフトウェア依存はリリースごとの仮想環境に分離する。共有PHP、Python、WP-CLI、WordPress本体は既存サイトの更新手順で管理する。
- 集計は、最新4日分を避けた28日を日本時間の日付で選び、GSC確定値とGA4のホスト名別集計を1行に記録する。GA4収益とASP確定収益は別列。任意の非公開 `finance-jpy.csv` に `date,confirmed_revenue_jpy,cost_jpy` を入れると期間合計を表示する。ASPからの自動取得はこの処理に含まれない。
- GitHub運用報告を有効にするには `github_reports:true` とサイトリポジトリの `report_commit` に完全なコミットSHAを指定する。専用トークンのCommit statuses書き込み権限が必要。報告はサイト・処理名・成功／失敗のみ。
- `run` の日次ログは30日より古いものを整理する。固定名の同期ログは実行ごとに上書きする。障害時はサイトを停止し、ログと下書きIDを照合してから再開する。公開記事と既存cronに対する自動復旧操作は行わない。

## まいにゅーぎあー・みんなの期待値の初回GitHub入稿

| サイトキー | WordPress | 非公開入稿リポジトリ内のブランチ |
| --- | --- | --- |
| mynewgear | mynewgear.cyou | mynewgear-intake |
| minna | kajiplus.info | minna-intake |

未公開原稿の保管には、所有者 kattun8969 の非公開リポジトリを使う。2サイトで同じ入稿先を使う場合もブランチは分ける。各サイトの `config/common-runtime.json` に `github_intake_repository` を追加し、所有者を除いたリポジトリ名を設定する。各サイトの `config/github-intake.token` に対象リポジトリの Contents 読み取り用トークンを権限600で置く。初回は `publish_enabled: false` と `batch_limit: 1` を指定する。

各ブランチの `inbox/rollout-smoke-test/` に対応するテスト原稿（`article.json`、`article.html`、`cover.webp.b64`）を配置する。マニフェストの `site` は表のサイトキー、`status` は `draft` とする。各サイトの `common-release.sha` にレビュー済みのコミットを設定する。

```bash
launcher="$HOME/automation-common/bin/conoha-release.sh"
site=mynewgear # 2サイト目は minna
"$launcher" "$site" sync &&
"$launcher" "$site" run check &&
"$launcher" "$site" run init-sheet &&
"$launcher" "$site" run ingest --github-inbox-id rollout-smoke-test &&
"$launcher" "$site" run ingest --github-inbox-id rollout-smoke-test
```

初回テスト時のモードは `active`。接続確認で `github_intake: ok`、初回入稿で `processed: 1`、再実行で `processed: 0` を確認する。投稿IDが管理シートと一致し、WordPressの下書きプレビューで本文・本文画像・アイキャッチが表示されることを確認してから、そのサイトの定期実行を登録する。

## 3サイトの作業状況とcron

既存の共通管理スプレッドシートに `ConoHa work trunkroom`、`ConoHa work mynewgear`、`ConoHa work minna` を使う。既存の入稿・集計タブは従来どおり。既存の runner.py は任意ジョブの起動、health.sh は疎通確認、poll.sh は共通リリースのステージングに継続使用する。作業台帳は入稿結果を持つ site_runtime.py で更新し、既存の共通ロック・ログ・Sheets書き込みを使う。設定に `"work_tracking": true` を追加する前に、対象サイトで `run init-work` を実行してタブの所有マーカーと列を確認する。

GitHubで指示を出すときは `wp-317` などの作業IDを指示に書き、承認済み原稿を `inbox/wp-317/` に配置する。明示操作で対象を絞るには `run ingest --github-inbox-id wp-317` を使う。Drive入稿の作業IDはZIPのSHA256。原稿を配置する前や人が担当する作業は、担当者が `run work-status --work-id wp-317 --status 受付済み` のように報告する。GitHubでコメントを作っても、ChatGPTやWorkがサーバーから起動されたり、担当が受領済みになったりはしない。

状態は未受付、受付済み、実行中、一部完了、エラー、ユーザー操作待ち、検証待ち、完了。入稿成功はWP側で読み戻した時点で「検証待ち」になり、本文やプレビューを確認した担当が「完了」を記録する。画像数は下書きで確認した素材数で、既存メディアの再利用を含む。過去の行で確認できない画像数や時刻は空欄のままにする。

同一原稿の失敗は最大3回で停止し、修正したGitHub原稿のファイル構成や内容が変わると再開する。環境側を修正した場合は対象指定に `--retry-work` を付けて明示的に1回実行する。失敗した原稿は後続原稿を止めない。Sheetsへの転記が失敗したときはローカルの台帳を残し、次回の処理や `run init-work` で転記を再開する。下書きの二重登録防止は既存のハッシュと投稿照合を使う。

`run work-read` はSheetsから作業行とcronの状態を読み戻す。統合管理チャットからは同じ3タブの `A1:L2000` を読み、作業IDで突き合わせる。cronによる起動のみ `CONOHA_COMMON_CRON=1` を設定し、`cron:ingest` と `cron:report` の最終実行日時を記録する。既設cronは該当する2行のランチャー呼び出し前に環境変数を追加する。稼働途絶の基準は入稿75分、日次集計26時間。記録がなければ「未観測」。手動実行や人による受付報告はcronの稼働を更新しない。同期処理の異常は引き続き既存の同期ログで確認する。

## トランクルームの画像のみ入稿（Issue #52）

通常チャットで作る原稿には、画像をあとから入れる箇所に `<!-- conoha-image:position -->`、`<!-- conoha-image:station-map -->`、`<!-- conoha-image:minimum-card -->`、`<!-- conoha-image:recommended-card -->` を必要な分だけ置く。既存下書きは同名の相対画像、またはマニフェストに指定した現在の `replace_src` で置換できる。参照が重複する場合や該当箇所がない場合は、対象箇所を確認してから再入稿する。アイキャッチは `cover.webp` を指定した場合だけ更新する。

画像の格納先は承認済み記事と同じDrive入稿フォルダ、または非公開の `trunkroom-intake` の `inbox/<作業ID>/`。画像用の `article.json` は以下の形式。投稿IDまたはslugを一方だけ指定し、変更する画像だけを含める。

```json
{
  "schema": 1,
  "kind": "draft-images",
  "site": "trunkroom",
  "post_id": 2618,
  "assets": [{"filename": "cover.webp"}]
}
```

Drive用には同じディレクトリにWebP素材を置いて `python3 draft_images.py article.json hasune-images.ready.zip` を実行する。パッカーがSHA256を入れたマニフェストと画像だけをZIPに格納する。GitHub用には `article.json` の各素材に `sha256` を入れ、各WebPを `cover.webp.b64` のようにBase64のテキストとして置く。画像は1枚500,000バイト以下。本文ファイルは含めない。

本文用4種の素材には `link` が必要。 `position.webp` と `station-map.webp` は該当駅の JapanTrunkRoom 一覧、カード2種は JapanTrunkRoom または蓮根原稿で使われている公式サイト（加瀬・ハローストレージ・スペラボ）の店舗詳細URLを指定する。既存画像のURLがハッシュ名になっている場合は、現在のWordPressメディアURLを `replace_src` に指定する。同じURLの画像が複数ある場合は、現在のaltを `replace_alt` に指定して一意に絞る。ASPリンクに含まれる画像は自動差し替えを停止する。

### 蓮根駅の初回確認

レビュー済みリリースをトランクルームだけに反映したあと、以下で下書きの画像と現在のアイキャッチIDを確認する。

```bash
launcher="$HOME/automation-common/bin/conoha-release.sh"
"$launcher" trunkroom run inspect-images --post-id 2618
tail -n 2 "$HOME/automation-common/logs/common-trunkroom-$(TZ=Asia/Tokyo date +%F).log"
```

既存の `common-runtime.json` に `"draft_images_enabled": true` を追加した状態で、初回は承認済みZIPのSHAを指定して `run ingest --expect-package-sha <ZIPのSHA256>`、または承認済みGitHub作業IDを指定して `run ingest --github-inbox-id <作業ID>` を実行する。結果が投稿ID 2618で、同じ入力を再実行すると0件になることを確認する。通常運用では既存の入稿cronが同じ処理を実行する。管理シートは従来の下書きIDを保持し、ローカルの入稿レシートに役割別の画像ID・URLとアイキャッチIDを記録する。

画像の変更で元の下書きの承認済みスナップショットが変わるため、画像差し替え後の公開は確認後に既存の編集フローで承認する。
