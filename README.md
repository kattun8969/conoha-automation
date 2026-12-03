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
