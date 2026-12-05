# まいにゅーぎあーの記事公開とリライト

ConoHa上の専用cronが30分ごとに [GitHubの公開キュー](https://github.com/kattun8969/mynewgear/blob/main/articles/conoha-jobs.json) を読み込み、WordPressを更新する。通常チャットから原稿と画像をGitHubへ登録し、キューへ1件追加すれば処理が進む。サイトの既存の下書き入稿・公開cronとは同じロックで直列に実行する。

## 初回導入

このディレクトリを含むGitコミットの完全なSHAを指定し、既存のSSH接続でConoHaに入ってから導入スクリプトを実行する。

```bash
bash install-mynewgear-editorial.sh <40桁のGitコミットSHA>
```

既存のPython、PHP、WP-CLI、WordPressユーザー、GitHub intakeのトークン設定を使用する。導入スクリプトは既存のcrontabを保存し、まいにゅーぎあー専用行を追加して、最初の処理を即時実行する。実行結果は `~/automation-common/logs/mynewgear-editorial.log` に続けて記録される。

## 通常チャットからの投入

`articles/conoha-jobs.json` に `schema: 1`、`site: "mynewgear"`、`jobs` 配列を置く。ジョブIDはリライトの版ごとに新しくする。中身を変更する場合も新しいIDを使う。原稿や画像の `sha` はGitHub Contents APIが返すblob SHAを使う。作業済みで復元の予定がないジョブはキューから外せる。サーバーの処理記録は保持される。

| 項目 | 指定 |
| --- | --- |
| `id`、`slug` | 一意の作業ID、WordPressの投稿スラッグ |
| `action` | `create` は新規作成と公開。既存下書きは `publish_draft`。公開済みの更新は `rewrite` |
| `post_id` | `publish_draft` と `rewrite` で必須。ID・スラッグ・公開状態を照合 |
| `title` | `create` では必須。指定しなければ既存タイトルを保持 |
| `body` | `{"path":"articles/対象/原稿.html","sha":"blob SHA"}`。省略時は本文を保持して指定された画像や商品を適用 |
| `section` | 指定した `id` を持つ `section` を適用。初回は既存の同IDの節を探し、なければ末尾に追加。次回は同じ節だけを置換 |
| `assets` | ファイル名をキーに、原稿と同じ `path`・`sha` の形式で画像を指定。HTMLでは `asset://cover.webp` のように参照 |
| `featured_image` | `assets` に記載したファイル名 |
| `replace_images` | 元画像の完全なサイト内URLをキー、`assets` のファイル名を値にする。元画像を使っている本文の `img` を更新 |
| `products` | `data/product-master.json` の商品キーの配列。WordPress側でPochippの商品ID・タイトル・公開状態・カード画像を照合 |
| `direct_links` | 正式な個別成果リンクを置く商品キーの配列。商品マスターの `allowed_shops` とサイト側の登録URLが必要 |
| `require_affiliate` | `true` なら、指定商品ごとに確認できる成果リンクが必要 |

Pochippは公式のショートコードを使用する。商品カードの購入ボタンはWordPressでレンダリングし、成果計測パラメータを含む既知のASP形式のURLを検証する。通常の販売店リンクや検索URLは成果リンク件数に含めない。ASP側で提携が有効かどうかや実際の成果発生はASPの管理画面で確認する。

個別リンクを利用する場合、`~/mynewgear-system/config/editorial-affiliates.json` を権限600で作成する。形式は `{"商品キー":{"承認済みショップ名":{"provider":"accesstrade","url":"登録済み成果URL"}}}`。ショップが商品マスターで承認されていることとURL形式を確認してからリンクを追加する。成果リンクや認証情報はGitHubの公開キューやcronログに記録しない。

## 確認と復旧

```bash
py="$HOME/automation-common/runtime/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12"
job="$HOME/mynewgear-system/editorial-runtime/current/mynewgear-editorial/mynewgear_editorial.py"
"$py" "$job" --job <作業ID>           # 書き込まずに現在の対象・原稿・商品を照合
"$py" "$job" --job <作業ID> --verify  # 適用後の公開ページと保存値を照合
"$py" "$job" --job <作業ID> --restore # 適用前の本文・タイトル・スラッグ・公開状態・アイキャッチを復元
```

- 投稿ID、パーマリンク、既存リンク・画像・埋め込みを照合する。原稿の差し替えで既存要素が消える場合は保存前に止める。
- 元の投稿内容と更新予定値を `~/mynewgear-system/common-runtime-state/editorial/` に保存する。更新後はWordPressの保存値と公開ページを読み返し、不一致なら自動で復元する。途中で別の編集を検出した場合はその編集を保護し、復旧が必要な旨を記録する。
- 本文・アイキャッチ用の画像はSHAで再利用する。復元時も他記事から参照され得る添付ファイルは削除しない。
- 公開HTMLで新規追加の本文要素・画像・リンクを検証する。公開ページでのリンク表示を照合し、広告のクリックは発生させない。

ローカル回帰テストは `php test-editorial.php /path/to/wordpress` で実行できる。

## 3サイト共通の非公開編集キュー（候補版）

公開原稿の新規作成は従来のサイト別入稿で行う。非公開編集キューは `kattun8969/conoha-intake:main` の `editorial/<site>/jobs.json` を読む。対象キーは `mynewgear`、`trunkroom`、`minna`。公開済み記事の本文・画像・アイキャッチ・広告差分は、従来のギター用と同じWP-CLI処理で保存前チェックと公開後の読み戻しを行う。

- マニフェストは `{"schema":1,"site":"minna","jobs":[...]}`。作業IDは `edit-` から始める。原稿・画像は先に `editorial/<site>/<WPスラッグ>/` に登録し、マニフェストで各ファイルのGit blob SHAを指定する。
- トランクルームと期待値では公開済み記事に対する `rewrite` のみ。本文を変更する場合は `section` を必須とし、既存の他の節を保持する。他サイト画像URLの置換、期待値ツールのコード変更、自動公開指示は対象外。既存のASP・商品リンクはWordPressのサイト設定に従う。個別広告は `direct_links`、サイト別 `editorial/<site>/product-master.json`、実機側の承認済み `config/editorial-affiliates.json` がそろっている場合に追加できる。
- 本処理のトークンは各サイトの `config/editorial-intake.token` に権限600で置く。非公開入稿庫のみ選択したContents読み取り権限。テストは `--private-queue --site <site> --job <ID>` を指定し、`--execute` を付けずに実行する。
- 本番書き込みはサイト設定 `editorial_private_enabled: true` の場合だけ動く。レビュー済みリリースの `run-private-editorial.sh <site> --job <ID>` は、実行後に既存管理シートの `ConoHa work <site>` へ転記し、行を読み戻す。ログは `~/automation-common/logs/<site>-editorial-private.log`。同一作業IDの繰り返し失敗は3回で定期処理対象から外す。原稿や広告の指定を修正したら新しい作業IDを使う。一時的な実機障害の解消後は同じIDを指定して再試行できる。
- 既存のギター用コマンドは同じ引数で動作する。ギター用ジョブは旧経路と非公開経路に二重登録しない。稼働開始はサイトごとの読取テストと実記事の差分確認後に行う。

### ConoHa共通ランタイムの登録仕様

通常チャットから非公開リポジトリの `main` に登録する。保存済みの素材とGit blob SHAを先に準備してから、`editorial/<site>/jobs.json` に追加する。既存のConoHa入稿cronに続いて編集とSheets同期を実行する。GitHub ActionsやWorkの起動は不要。

公開記事の `rewrite` は従来の承認を得た差分だけに `approved: true` を付ける。公開状態は維持する。新規公開と下書き公開は従来の公開経路へ登録する。検証専用の `edit_draft` は既存の確認下書きでのみ利用し、投稿IDとslugを照合して下書き状態を維持する。素材を変更した場合は新しい作業IDを発行する。処理済みの同一IDは再実行してもWordPressを書き替えない。

実行後は既存の `ConoHa work <site>` の作業ID、WP投稿ID、状態、画像数、エラー、試行回数を確認する。上位の処理状態は `ConoHa v1 <site>` の `job:editorial` に出る。必要時は対象サイトの `editorial_private_enabled: false` で停止する。専用トークンがある場合は優先し、省略時は稼働済みの同じ非公開入稿庫向け読み取りトークンを共有する。
