# mynewgear.cyou｜ConoHa cron経由の自動公開・検証手順

更新：2026-12-04。**現時点でConoHa SSH実行ログは取得していない。自動公開成功とは報告できない。**

## 現状のコード監査
このリポジトリのmainに確認できるコード:
- `poll.sh`：approved-release.txtのSHAを取得して**ステージングのみ**（本番有効化なし）
- `stage.sh`：固定SHAのrunner.py/test_runner.pyをテスト・配布する（本番cron変更なし）
- `health.sh`／`wp_probe.py`：WordPressを**読み取り確認のみ**
- `runner.py`：ローカル設定に登録されたジョブを起動する**汎用ランナー**。どの実ジョブが設定されているかはConoHaの私有設定にある
- `article_package.py`：`article.json`、`article.html`とWebPアセットの**検証のみ**。WordPressへPOST・メディア登録・公開はしない
- `mynewgear_cron_probe.py`：今回追加の読み取り専用診断。cronのmynewgear参照有無、wp-cli／WPパス、対象slugの投稿状態だけ確認し、秘密値・cron全文は出力しない

**結論：公開リポジトリ単体では「cronでGitHub intake→WordPress公開」の実装・実行は証明できない。** ConoHaの既存私有`$HOME/mynewgear-system`のapp/config/cronと最新ログを照合する必要がある。

GitHub Actions `mynewgear/.github/workflows/wordpress-rest-sync.yml` は別系統で、2026-12-04に`zoom-neurig-guide` post ID 1439を公開した実ログがある。この成功とConoHa経由成功を混同しない。

## SSHでの診断（読み取り専用）
ConoHaサーバーにログインした状態で:

```bash
umask 077
mkdir -p "$HOME/automation-common/bin"
curl -fsSL --proto '=https' --tlsv1.2 \
  'https://raw.githubusercontent.com/kattun8969/conoha-automation/main/mynewgear_cron_probe.py' \
  -o "$HOME/automation-common/bin/mynewgear_cron_probe.py"
python3 "$HOME/automation-common/bin/mynewgear_cron_probe.py" --slug zoom-neurig-guide
```

実行結果はJSON。**認証情報・設定ファイルの中身・cronコマンドラインは出力しない**。必要ならJSONのみユーザーから受領。

## 判定方法
- `cron.references_ingest=false`：ユーザーcrontabに公開/入稿処理の明確な名前が見つからない。**cron不在を断定する値ではない**。別ユーザーcron・systemd・名前が違う処理の場合もある
- `paths.mynewgear_system_exists=false`：想定のサーバー領域で稼働確認不能。ログインユーザー・実パスを見直す
- `wordpress.wp_cli_query_ok=true`：サーバー内WP-CLIで投稿参照できた。**投稿がConoHa cronで作成された証明ではない**
- `wordpress.posts`に`id=1439,status=publish`など：WordPress上のNEURIG公開記事が存在（GitHub Actions公開に由来）
- `cron.references_ingest=true`：cronの定義に関連キーワードが存在。**起動時刻・ジョブ成功・実際の書込みの証明にはならない**
- 現段階でcronの実動作を証明するには、cronログの`run_id`・processed件数・WP post IDと、WP上の作成/更新情報を合わせることが必要

## 安全なエンドツーエンド実証（サーバー設定が確認できた後）
1. 既存ジョブが読んでいる入力ディレクトリ、GitHub branch、ZIP構造、`status=draft`対応、WP書込み処理の実体を確認
2. 実施前にWP slugで既存記事がないことを確認。**NEURIGはすでにpost 1439で公開済みのため、新規の自動公開試験に使わない**
3. 最小のテスト記事を独自slugで **draft** に入稿。投入ファイルのハッシュと結果post ID/slug/本文を照合
4. **公開モードがコードにありオーナー承認がある場合のみ**同一のpost IDをpublishに昇格。新規記事を二重作成しない
5. ログ・WordPress API/CLIの`status=publish`・URLで実証。成功時GitHub Issueへ証拠を残し、失敗時は原因と次の対処を記録
6. テスト記事は公開後に非公開化／削除するか、正式記事へ昇格する方針を事前に決める

## 機能が未実装なら
- ConoHaの`mynewgear-system`にWP認証済みの入稿処理またはローカルWP-CLIを接続する必要がある
- GitHub SecretsをConoHaから直接取得することはできない。**GitHub ActionsのSecretsをHTTPで取ってこようとしない**
- ConoHa上のWordPressルートへのWP-CLIが利用できるなら、同一サーバーでの管理権限を確認して使える（GitHubにパスワードを書かない）
- `article_package.py`は`status=draft`しか受け付けない。manifestだけ`publish`に変えても動かない
- 開発・検収担当：ConoHa共通基盤。記事本文・画像・ASPの後追い修正：②Work（制限解除後）／GitHub Issuesで管理

## 報告方法
ユーザー方針：「正常終了なら個別報告不要、失敗時はGitHubへ記録して次の指示時に報告」。ConoHaの実サーバー実行権限がないことは**未検証／アクセス制約**として扱い、技術的失敗と混同しない。
