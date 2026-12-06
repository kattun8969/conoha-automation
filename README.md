# ConoHa共通運用基盤

既存の監視とステージ用の `health.sh`、`stage.sh`、`poll.sh` を維持する。`conoha-release.sh` を追加のランチャーとして使用する。サイト別に承認したリリースと設定を使用する。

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

## ギター・スロットのGitHub入稿（追加実装・実機検証前）

同一形式の入稿パッケージを以下の固定ブランチで受け付ける。

| site | repository | branch |
|---|---|---|
| trunkroom | kattun8969/trunkroom-growth | trunkroom-intake |
| mynewgear | kattun8969/conoha-intake | mynewgear-intake |
| minna | kattun8969/conoha-intake | minna-intake |

各ブランチの `inbox/<入稿ID>/article.html`、画像の `<名前>.webp.b64` を先に配置し、整合する `article.json` を最後に配置する。マニフェストの site は対象サイトと一致させる。原稿の公開状態は draft 固定。入力ブランチには機密情報を置かない。ギター・スロットの入稿元は非公開 conoha-intake に限定する。トランクルームは実証済みの旧経路を維持する。

各サイトの config/github-intake.token は権限600、対象リポジトリのContents Read-onlyのみ。既存github.token、github-report.tokenとは別ファイル。専用トークンがない場合は従来通りDriveのみ。トランクルームのブランチ・トークン・処理順は維持する。承認済みSHA適用後に check、対象ID指定の ingest、再実行、WP下書きと画像の読み戻しを確認するまで展開完了としない。cronとpublish_enabledは変更不要。

## 3サイトの運用

`trunkroom`、`mynewgear`、`minna` ごとに、非公開の `config`、`common-runtime-state`、`common-releases` を利用する。GA4プロパティとWordPressユーザーは各サイトの値を指定する。GSCのドメインプロパティを共有していない場合は、同じドメインのHTTPS URLプレフィックスを指定する。

- `off` ですべての定期処理を停止、`monitor` で集計のみ、`active` で集計と下書き入稿を再開する。既存共通のPAUSEファイルも尊重する。
- バージョン更新では対象サイトのローカルSHAだけを変更する。cronで新しい版を取得し、テストとPHP構文チェック後にアクティブ版を切り替える。取得・テスト失敗時は元の版が残る。`rollback` では直前版に切り戻し、次のcronでも戻した版を使用する。初回版には切り戻し先がない。切り戻しの対象はコードと依存で、すでに保存された記事やシート行は維持する。
- ソフトウェア依存はリリースごとの仮想環境に分離する。共有PHP、Python、WP-CLI、WordPress本体は既存サイトの更新手順で管理する。
- 集計は、最新4日分を避けた28日を日本時間の日付で選び、GSC確定値とGA4のホスト名別集計を1行に記録する。GA4収益とASP確定収益は別列。任意の非公開 `finance-jpy.csv` に `date,confirmed_revenue_jpy,cost_jpy` を入れると期間合計を表示する。ASPからの自動取得はこの処理に含まれない。
- GitHub運用報告を有効にするには `github_reports:true` とサイトリポジトリの `report_commit` に完全なコミットSHAを指定する。専用トークンのCommit statuses書き込み権限が必要。報告はサイト・処理名・成功／失敗のみ。
- `run` の日次ログは30日より古いものを整理する。固定名の同期ログは実行ごとに上書きする。障害時はサイトを停止し、ログと下書きIDを照合してから再開する。公開記事と既存cronに対する自動復旧操作は行わない。

## みんなの期待値：先行自動公開（開発版）
既存ingest cronを再利用する。非公開conoha-intakeのminna-intakeブランチのみ、完成稿のパッケージIDを release- で開始し、article.json に boolean の auto_publish:true を追加。status は draft のまま。これは①の完成稿の識別であり②の承認ではない。テスト・非公開・プレビューは従来のdraftのみ。サイト設定 publish_enabled が true の場合だけ公開。導入前機種の既存掲載条件と根拠確認は制作側で遵守する。公開後はWPの同一snapshot、HTTP 200・HTML内の投稿IDを検証し、Sheets published:<sha> にID/URL/hash/日時を記録。HTTP照合失敗時は公開済みでも未確認として扱い、同じ投稿IDで再検証する。新規記事を優先し、失敗はローカルとSheetsに記録。既存記事更新、画像のHTTP確認、ブラウザ表示検証は別機能。既存2サイトの公開設定は変更しない。

## 日付を指定して再集計

日次cronはこれまでの28日集計を維持する。コード更新後は手動で以下のように実行できる。

```sh
launcher="$HOME/automation-common/bin/conoha-release.sh"
"$launcher" minna run report --period weekly
"$launcher" minna run report --period monthly
"$launcher" minna run report --start 2026-11-23 --end 2026-11-29
```

週次は月曜〜日曜、月次は暦月。最新4日分を避け、確定集計の対象になる最新の完了週・完了月を選ぶ。任意期間は両端を含む。期間別の行キーで既存28日行を維持し、同期間の再集計で同じ行を更新する。日次cronの最新結果は手動の期間集計で上書きしない。

## 非公開GitHub入稿の結果と再実行

既存管理シートの `ConoHa work <site>` に入稿ID、試行回数、最終実行日時、対象リビジョン、WP投稿ID・状態、失敗理由、次の操作を表示する。公開照合済みは「完了」、下書き保存済みは「検証待ち」と記録する。作業行の書き込みに失敗した場合は作業記録をConoHaに保存し、次のGitHub入稿処理で再同期する。新しいワーカーによる既存案件の履歴補完は行わない。

同じ入力のslug衝突は最初の失敗で自動処理から外す。他の失敗は同一入力で3回に達すると自動処理から外す。WPの対象を照合してから入力を修正すると次のcronで改めて処理される。一時的な通信障害が解消したあとに同じ入力を処理する場合は、実機で入稿IDを明示して実行する。古い原稿を既存記事の更新指示として再投入するとslug衝突になる。

通常チャットからは管理シートを読み、`ConoHa v1 <site>` の `job:ingest` 行と `ConoHa work <site>` の個別行を確認する。実機のstdout、ローカルジャーナル、同期ログの全文はConoHaの認証済み環境で確認する。新しい版で実行されたcronの行には `release` が追加される。

## 通常チャットからの即時実行（Issue #8）

GitHubの書き込みが使える通常チャットは、非公開の `kattun8969/conoha-intake` の `main` に原稿をストックし、`dispatch/jobs.json`（`{"schema":1,"jobs":[]}`）へ作業を登録する。ConoHaがこのファイルを毎分取得する。GitHubの書き込みと既存Sheetsの読み取りに対応するチャットが必要。公開HTTP API、GitHub Actions、Workによる定期実行は使わない。原稿、画像、承認済み広告マスター、参照先を揃えてから作業を登録する。

共通フィールドは `id`（`now-` から始まる固有ID、90文字まで）、`site`（`trunkroom`、`mynewgear`、`minna`）、`operation`、`attempt`（初回1）とする。作業IDは全サイト共通で再利用しない。同時登録は最新のファイルSHAで競合を検知し、既存の未完了行を保存する。処理済み行は、台帳の結果を確認してからキューから除ける。

| operation | 追加フィールド | 実行と承認 |
| --- | --- | --- |
| `intake` | `package`、`package_sha`、`slug` | サイト別の既存非公開入稿ブランチに用意したパッケージを下書きに入稿。 |
| `publish_new` | `package`、`package_sha`、`slug`、`approved:true` | 公開承認を確認し、`release-` パッケージに `auto_publish:true` と `publication:{"mode":"auto","review":"passed"}` を指定。現在の本番設定では `minna` のみ。 |
| `publish_draft` | `package_sha`、`post_id`、`slug`、`approved:true` | 既存入稿台帳に記録された下書きを承認後に公開。読み戻し時の下書きと一致する場合だけ実行。現在の本番設定では `minna` のみ。 |
| `edit` | `job` | 同じコミットの `dispatch/editorial/<site>/jobs.json` にある編集作業ID。本文・画像・正式広告リンクの変更は従来の編集形式で登録する。 |

`package_sha` はGitHubのblob SHAや本文SHAではなく、`GitHubInbox.ready_zip` が生成する固定メタデータのZIPのSHA-256。既存下書きでは入稿台帳から取得し、新規では同関数で検証済みの入稿ファイルから算出する。入稿庫に置いた新規公開原稿は従来の入稿cronから先に処理されることもある。同じ原稿の同じ投稿が公開済みなら読み戻して照合する。

編集キューの形式は `{"schema":1,"site":"minna","jobs":[...]}`。編集素材は `editorial/<site>/<slug>/` の対象フォルダに置き、参照は `path` とGit blob SHAを指定する。広告マスターは `dispatch/editorial/<site>/product-master.json` に置く。既存公開記事は `rewrite` と `approved:true`、検証用下書きは `edit_draft` を指定する。固定ページのTOPを更新する場合は `rewrite_top`、`approved:true`、実際の固定ページID・slugと本文 `section` を指定する。最新の投稿を表示するTOPやテーマから構成する部分はこの形式の対象外。

既存管理シートの `ConoHa work <site>` で作業IDを検索して、状態、実行日時、試行回数、投稿ID、WordPress状態、公開URLまたは次の操作、エラーを取得する。サイトが停止中やリリース切り替え中なら次の巡回まで待つ。エラー時は原因を直し、既存行の `attempt` を1増やす。編集指示自体を修正した場合は新しい `edit-` IDを作成して参照を変更する。成功済みの作業IDを再登録しても実行回数は増えない。公開URLとIDが確認できるまで依頼者に公開済みとは報告しない。管理シートに出ない詳細はConoHaの認証済み環境で確認する。

ConoHaのcronに次のコマンドを毎分で1件登録する。既存cronの登録は保持する。先に `dispatch/jobs.json` を空で作成して固定リリースを適用し、毎分ジョブの登録後、検証用の作業を投入して台帳を読み戻す。

```sh
cd "$HOME/minna-system/common-releases/current" && ./venv/bin/python dispatch.py >> "$HOME/automation-common/logs/dispatch-current.log" 2>&1
```

### トランクルームの個別承認公開
自動公開設定 `publish_enabled:false` は維持する。オーナーが明示承認した既存下書きに限り、認証済み非公開 dispatch の `publish_draft` に `approved:true`、正確な投稿ID・slug・パッケージSHAを指定する。WPの保存済みスナップショットと一致する場合だけ公開し、公開URLの投稿IDも照合する。新規自動公開や旧cronは有効化しない。編集後に保存済みスナップショットが異なる場合は対象を再照合し、無理に公開しない。
