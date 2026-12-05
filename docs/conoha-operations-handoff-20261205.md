# ConoHa記事運用の引き継ぎ（2026-12-05 JST）

## 通常チャット・定期タスクでの運用

まいにゅーぎあーの制作・公開・既存記事更新は、通常チャットからGitHubの `kattun8969/mynewgear:main` に登録する。原稿・画像は `articles/<記事スラッグ>/`、作業指示は [articles/conoha-jobs.json](https://github.com/kattun8969/mynewgear/blob/main/articles/conoha-jobs.json)、商品情報は [data/product-master.json](https://github.com/kattun8969/mynewgear/blob/main/data/product-master.json) を使用する。ConoHa WINGの「まいにゅーぎあー 記事公開・リライト（30分間隔）」が毎時20分・50分に処理する。新規・更新・原稿準備の日常作業はこの経路を使う。

キューの外側は `{"schema":1,"site":"mynewgear","jobs":[…]}`。原稿・画像を先に登録し、対象ファイルのGit blob SHA（40桁）をキューに指定する。作業IDは一意とし、原稿・仕様を修正した場合は新しい作業IDを使う。既存キューの編集は取得したファイルSHAを使って競合を防ぐ。仕様全体は [まいにゅーぎあー公開・リライトのREADME](../mynewgear-editorial/README.md) を参照。

- 新規作成と公開の例は `{"id":"example-create-v1","action":"create","slug":"example-gear","title":"記事タイトル","body":{"path":"articles/example-gear/article.html","sha":"＜そのファイルのGit blob SHA＞"}}`。
- 既存の下書きを初めて公開する場合は `action:"publish_draft"` と `post_id`、実際の `slug`、原稿の `body` を指定する。
- 公開済み記事を更新する例は `{"id":"saucy-dog-ishihara-update-v2","action":"rewrite","post_id":1445,"slug":"saucy-dog-ishihara-soundmake","section":"mng-sound-first-v2","body":{"path":"articles/saucy-dog-ishihara/rewrite-v2.html","sha":"＜そのファイルのGit blob SHA＞"}}`。`section` を付ける場合、HTMLに同じIDを持つ `<section>` を含める。該当セクションがない初回のみ末尾に追加する。
- 画像は `assets` にファイル名・パス・blob SHAを登録する。本文では `asset://ファイル名.webp`、アイキャッチは `featured_image:"ファイル名.webp"`、既存本文画像の差し替えは `replace_images:{"元の完全な画像URL":"ファイル名.webp"}`。
- 商品カードは `products:["boss-bd-2","zoom-ms-70cdr-plus"]` のように商品マスターのキーを指定する。成果リンクが必須なら `require_affiliate:true`。個別のASPリンクは商品マスターの承認済みショップとサーバー側の権限600の登録ファイルが両方必要。通常の商品URLや未承認ショップを正式成果リンクとして扱わない。

## 結果確認とエラー対応

- 定期ログは `~/automation-common/logs/mynewgear-editorial.log`。初回導入のログは `~/mynewgear-system/mng-deploy-e9b.log`。結果は作業ID、WordPress投稿ID、公開URL、画像、Pochipp商品ID、確認した成果リンク件数を確認する。公開URLが開けるだけでは今回の差分が反映された証明にならないため、ジョブの `verified` と本文を組み合わせて確認する。
- `already_verified` は検証済みジョブの再投入をスキップした結果。失敗した入力はログの `reason` を読んで修正する。`existing_links_would_be_lost` なら原稿に不足する既存URLを戻し、新しい作業IDで再登録する。`wordpress_editor_lock` は編集終了後に次回の定期実行を待つ。
- 元データと更新予定値は `~/mynewgear-system/common-runtime-state/editorial/` に保存。公開検証失敗時に自動で復元する。別編集との競合で `recovery_required` になった場合は追加投入を保留し、SSH上でログとバックアップを照合する。READMEの `--verify` と `--restore` を使って対象ID単位で確認・復元できる。
- 現行のまいにゅーぎあー用公開キューは、作業管理用Google Sheetsへ直接結果を書き込まない。従来入稿の管理タブと本ジョブの実行台帳を同一視しない。通常チャット・定期タスクからサーバーログを直接取得する経路も未検証。GitHub参照権限がある通常チャットは依頼を投入でき、公開ページを取得できる場合は読者向け表示を確認できる。

## サイト別の対応

| サイト | 既存の通常チャット経路 | 実装・検証の範囲 |
| --- | --- | --- |
| まいにゅーぎあー | `mynewgear:main` の `articles/conoha-jobs.json`。従来のGitHub入稿は `conoha-intake:mynewgear-intake` | 既存3投稿の更新、本文画像追加、アイキャッチ登録、Pochipp・計測形式を持つリンクを実機確認済み。ゼロから投稿を作る `create`、画像の置換、個別ASPの設定、障害時の本番復元は実機未検証。 |
| トランクルームナビ | `trunkroom-growth:trunkroom-intake` の `inbox/<作業ID>/article.json` など | 過去にGitHub経由の下書き入稿と画像ジョブを確認。既存の公開フローは [共通運用資料](chat-work-conoha-publishing.md) を参照。今回のまいにゅーぎあー向け更新処理は適用対象外。 |
| みんなの期待値 | `conoha-intake:minna-intake` の `inbox/<作業ID>/article.json` など | 既存の入稿・公開経路を利用。今回の作業では新規公開・既存記事更新の実機確認を追加していない。 |
| 共通運用 | `conoha-automation` はコード・運用資料。サイト別の入稿ブランチに作業を登録 | 3サイトを横断して新しい編集ジョブを発行する共通キュー、今回の編集ジョブのSheets反映は未実装。従来のサイト別 intake は別機能として存続。 |

従来の新規入稿パッケージには `article.json` と本文・必要画像を含める。既存経路の公開判断は `publication: {"mode":"auto","review":"passed"}` を使う。今回導入した `articles/conoha-jobs.json` はこのmanifestと異なる。

## 初回だけ管理画面を使った理由

ConoHa上に既存のSSH・WP-CLI・Python・Git環境がある。このWorkセッション自体には利用可能なConoHa SSH接続がなく、ログイン済みのWING管理画面からサーバー側で導入スクリプトを起動した。ジョブ欄の255文字制限があるため、チェックサム確認済みのファイルを公開領域外に一時配置し、チェックサムを再照合して起動した。ConoHaのGitでは `git -C` が利用できなかったため、その箇所をサブシェル内の `cd` に変更した。運用中のジョブは設置済みのPythonとWP-CLIを使う。原稿・商品マスター・画像・キューの変更に管理画面やファイルマネージャーは不要。プログラムを更新する場合は、既存のSSHで固定されたリリースSHAを指定して配布できる。SSHが使えないセッションに限り、サーバー上の設定変更やログ回収に管理画面を使う。

今後は「原稿・キュー更新は通常チャット」「ConoHa上の導入と障害時の作業は既存SSH」「公開結果は対象作業のログと公開ページを各1回」で進める。今回のような初回設定の試行を繰り返さない。

## 変更記録

- `conoha-automation` の `mynewgear-editorial/` に実行処理、WP-CLI処理、導入スクリプト、テスト、READMEを追加。[実装 5df54b3](https://github.com/kattun8969/conoha-automation/commit/5df54b386930210e95896bfe46411c2f05ea794c) · [旧Git対応・ConoHa稼働版 e9b5049](https://github.com/kattun8969/conoha-automation/commit/e9b5049f56ce44da08702a6805f4c27ed9bc5198)
- `mynewgear` の `articles/` にキュー、反映原稿2本とWebP画像2点を追加し、`data/product-master.json` を更新。Toruの既存販売店URLを修正してジョブをv2に更新。[登録 8d6c59e](https://github.com/kattun8969/mynewgear/commit/8d6c59e86dec6a13ef154aebadb1823ad6ae9120) · [URL修正 35947de](https://github.com/kattun8969/mynewgear/commit/35947ded62d93931e912f6fd85cd937ac208ba25)
- サーバーの `~/mynewgear-system/editorial-runtime/current` を稼働版に設定。ユーザーのcron設定はバックアップを保存。WINGの初回導入専用ジョブをOFFにし、運用用ジョブはON。公開領域外の導入ファイル、診断ログ、二重実行防止ディレクトリは作業証跡として保持。
- 実機検証済み: 羊文学 ID1254（新規アイキャッチ1453）、Saucy Dog ID1445（本文画像追加）、Mrs. GREEN APPLE ID1384（既存画像を維持して更新）。3件とも公開本文と2商品のPochippを確認し、今回の対象カードに紐づく成果計測形式のリンクを各7件確認。
- 11:50 JSTの定期実行で、成功済み3件はすべて `already_verified`。重複更新を防止できた。Toruの初回公開（ID1452）はv1・v2とも `existing_links_would_be_lost` で書き込み前に停止し、下書きを保持。失敗ジョブだけをキューから外した。[保留コミット d797a30](https://github.com/kattun8969/mynewgear/commit/d797a30aced36d4e2af8fb9e5a8b1b1a2ce4bc33)。直前のキューは [35947de時点](https://github.com/kattun8969/mynewgear/blob/35947ded62d93931e912f6fd85cd937ac208ba25/articles/conoha-jobs.json) を参照。再開時はSSHで保存本文のリンク差分を照合し、新しい作業IDで登録する。
