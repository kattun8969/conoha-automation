# ConoHa記事運用の引き継ぎ（2026-12-05 JST）

## 2026-12-06 共通編集キューの本番確認

通常チャットから非公開入稿庫に登録し、既存のConoHa入稿cronに続けてWordPressの編集とSheets反映が動作することを3サイトで確認した。本番検証の対象は既存の非公開下書き。

| サイト | 成功作業ID | WP投稿 | アイキャッチ | 広告リンク検証 |
| --- | --- | ---: | ---: | --- |
| トランクルーム | `edit-ops-trunkroom-20261206-v3` | 2698 | 2699 | 既存A8リンク |
| ギター | `edit-ops-mynewgear-20261206-v2` | 1462 | 1464 | 既存Pochipp・成果リンク |
| 期待値 | `edit-ops-minna-20261206-v3` | 471 | 472 | 検証用リンク、正式広告未検証 |

各成功は試行1回。意図的な素材ハッシュ違いは3サイトで `github_blob_mismatch` として記録された。ギターは修正後の再実行も `already_verified` のまま試行回数が1回で、重複更新の防止を確認した。トランクルームと期待値の `site_mismatch` はWP-CLIの実行スコープ内でサイト指定を明示して解消。確認済みテスト指示は稼働キューから除外し、失敗・成功の履歴は台帳に残した。

正式な登録仕様は [非公開入稿庫のREADME](https://github.com/kattun8969/conoha-intake/blob/main/README.md#既存記事の共通編集)。公開記事・広告素材の承認は従来の運用に従う。月次・任意期間の追加検証は保留。

## 2026-12-05 夜の確認と変更

- Toru `one-ok-rock-toru-20261205-v3` は WordPress の同一投稿1452にv3の本文を反映して直接公開。PR表記、商品カード3件、比較商品画像3点、もしも計測形式の購入リンクを公開ページで確認。アイキャッチは未設定。ConoHa実機ログでv3の `existing_links_would_be_lost` を9回確認した。v3と元下書きの差分にイシバシ楽器の検索条件の不一致があり、公開後に元のURLを戻して公開APIで再取得した。公開後、v3を専用キューから、旧版のマニフェストを入稿用ブランチから外した。[Toru公開記事](https://mynewgear.cyou/one-ok-rock-toru-soundmake)
- NEURIGの公開済み投稿1439を確認。アイキャッチ1444、比較機器3点の商品画像、計測形式のリンク、比較・購入判断の本文を確認。既存の公開slugを対象にした `create` は再送せず、専用キューから外した。ConoHa実機ログでは `source_target_mismatch` が8回発生。原稿ディレクトリ `zoom-neurig` と対象slug `zoom-neurig-guide` の不一致。公開済み投稿1439は本番で別途照合した。[NEURIG公開記事](https://mynewgear.cyou/zoom-neurig-guide)
- Keeleyの旧マニフェストは既存公開投稿1409と同じslugを新規入稿へ渡していた。旧マニフェストの撤去は前の作業で完了している。既存公開slugを渡すと新規入稿コードが `slug_conflict` で止めることをコードと回帰テストで確認した。12/05の実機ログに `release-keeley-caverns-v2-20261204` の `slug_conflict` が複数回記録されていることも確認した。[旧マニフェストの削除記録](https://github.com/kattun8969/conoha-intake/commit/b7ec02cf4869260c7cfc30276649b65ea4b370a8)
- 週次・月次・期間指定のレポート、GitHub入稿ID単位の台帳同期、同一入力の反復失敗の自動隔離をテスト済み。みんなの期待値で20:12 JSTの `job:ingest` に新しいリリースSHAを確認。トランクルームとギターにも同じ版を展開。12/6 00:12 JSTの既存入稿cronで3サイトとも同一リリースSHA・成功・新規0件を読み戻し、前回の検証原稿を再登録していないことを確認。12/6 00:44 JSTにオーナー許可済みの一時ジョブで3サイトの週次集計（11/23〜11/29）を実行し、各タブの `metrics:weekly:2026-11-23:2026-11-29` を読み戻した。GSCのクリック/表示はトランクルーム10/1,101、ギター121/1,988、期待値1/63。GA4セッションはトランクルーム100、ギター・期待値は空欄。一時ジョブは実行確認後に削除済み。月次・任意期間の実行は未検証。[実装](https://github.com/kattun8969/conoha-automation/commit/7525261d7d39dbe6d74e728c802a528b59b41d05)
- 20:12 JSTの新規入稿試験を既存管理シートのZIP SHA256と照合。トランクルーム2698、ギター1462、期待値471。3件とも画像付き下書きで、期待値では `ConoHa work minna` へ作業IDと試行1回も反映された。
- 3サイトの共通編集キュー、既存WordPress編集処理の横展開、編集結果を既存Sheetsへ自動転記・読戻しする処理は候補版。[PR #6](https://github.com/kattun8969/conoha-automation/pull/6) のREADMEに登録仕様と起動方法を記載した。既存の期待値計算ツールは専門担当の経路を使う。
- 通常チャットからは新規記事の登録、ギターの既存公開キュー登録、管理シートと公開ページの照合が可能。実機への初回設置、サイト単位の有効化、WordPressの非公開プレビュー、失敗ログの詳細確認、版の切り戻しには認証済みの操作環境、または既存SSHでの操作が必要。[非公開入稿の登録仕様](https://github.com/kattun8969/conoha-intake/blob/main/README.md) · [既存管理シート](https://docs.google.com/spreadsheets/d/1u2wU8w3dvYa5t5uEXSP8X3Z-Yc6tHKDxkbRDdhHsbEw/edit)

## 通常チャット・定期タスクでの運用

**実行順序（12/6）:** Toru 1452・NEURIG 1439の公開確認は上記の実機証跡を引き継ぎ、変更がない限り再調査しない。Toruのアイキャッチ不足は別の未完了案件。共通編集キューの本番有効化を待つ間も、稼働済みの新規入稿とギター専用編集経路で制作を継続する。週次11/23〜29は上記の確定期間の取得結果を使用し、28日集計で代用しない。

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
| トランクルームナビ | `trunkroom-growth:trunkroom-intake` の `inbox/<作業ID>/article.json` など | GitHub経由の画像付き下書き2698を実機確認済み。既存の公開フローは [共通運用資料](chat-work-conoha-publishing.md) を参照。今回のまいにゅーぎあー向け更新処理は適用対象外。 |
| みんなの期待値 | `conoha-intake:minna-intake` の `inbox/<作業ID>/article.json` など | 既存の入稿・公開経路を利用。画像付き新規下書き471の実機入稿と作業ID・試行回数のSheets反映を確認済み。共通編集キューによる既存記事更新は本番検証待ち。 |
| 共通運用 | `conoha-automation` はコード・運用資料。サイト別の入稿ブランチに作業を登録 | 3サイト共通編集キューとSheets転記はPR #6で候補版を実装済み。本番有効化・実機検証は未完了。従来のサイト別 intake は別機能として存続。 |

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

## 障害改善担当への移管（12/6）
共通編集キューの再試行隔離は [INC-001](https://github.com/kattun8969/operations-improvement/issues/1) と [PR #7](https://github.com/kattun8969/conoha-automation/pull/7) で管理。修正候補あり、動作・本番検証待ち。通常担当は重複開発せず既存入稿経路を継続する。次の操作は改善担当によるユニットテスト、統合、実機検証。解除条件は2回隔離・再投入防止・Sheets反映の実測確認。
