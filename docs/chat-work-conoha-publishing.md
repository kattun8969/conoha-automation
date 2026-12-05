# 3サイトの通常チャット・ConoHa記事運用

**2026-12-05 追記**。まいにゅーぎあーの公開・リライトは、[新しい運用資料](conoha-operations-handoff-20261205.md)のサイト専用キューを使用する。この資料の旧まいにゅーぎあー入稿経路は既存機能として存続する。

## 新規記事（通常チャット）
通常チャットが調査・検証・本文・画像・成果リンクをGitHub intakeに提出。完成記事のみarticle.jsonに publication: {mode: auto, review: passed} を付与。未完成はこの属性を付けず下書きで停止。
ConoHaの既存cronは 12/42分に ingest。新設github-auto-approve.pyが原稿manifest、元のpackage SHA、入稿receiptとWordPress ID/slugを照合し、private承認台帳へ記録。17/47分の公開cronが厳密なsnapshot照合後にpublish。
対象branch: trunkroom=kattun8969/trunkroom-growth/trunkroom-intake, minna=kattun8969/conoha-intake/minna-intake, mynewgear=kattun8969/conoha-intake/mynewgear-intake。
記事の公開後にはpost ID/URL/正常表示を証明し、実行できなければ公開済みとは主張しない。

## 共通記事品質
正しい一次ソース・日付・型番/機種/店舗の実在確認、数字/比較条件と出典、見出し/本文、モバイル幅320/375px、画像・内部リンク、PR表示を検査。未完成の公開を防ぐが、欠陥のない本文まで無限のチェックで止めない。
trunkroom: 実在する店舗と料金条件・比較・画像/地図・PRと成果リンク。
minna: 公式解析と期待値条件を混同しない。既存期待値/PAPIMO/投票とショートコードを保持。数値未確認は明示。
mynewgear: 正確な機種、比較根拠、画像、商品リンク、廃盤品の購入誘導回避。

## 従来の公開済み記事リライト（トランクルームナビ・みんなの期待値）
公開済み記事は現行ConoHa新規入稿エンドポイントで上書きできない（slug_conflict防止）。Workは現行WP post ID/URL/本文・バージョンを取得してからGitHub Issueの修正事項・出典を比較する。
Workが本文、画像、比較表、アフィリエイト導線と共通デザインを改善、旧版バックアップ→差分検証→同じpost IDを更新→公開URL/PC/320/375pxを検証→Issueへ結果と反映URLを記録。保留/失敗は原因・次の修正・担当者を明記。見た目のチェックだけで繰り返し停止しない。
この従来の intake から公開済み本文を更新する共通経路は未実装。まいにゅーぎあーの公開済み記事は、専用キューによるConoHa更新を利用する。

## 2026-12-04時点の導入記録
2026-12-04時点で新規記事のGitHub autoapprovalコードはコミット済みだが、ConoHaサーバーのcron runnerを差し替え、github-auto-approve.pyを配置する作業が残る。GitHub側コードの追加だけで完全自動稼働したとはみなさない。
試験記事、みんなの期待値 ID452、まいにゅーぎあー ID1435/1436 は自動公開禁止。

## ユーザーの操作
新規記事: 『次の記事を作成して公開して』。完了した記事だけをmanifest経由で自動公開し、URLを報告。
まいにゅーぎあーのリライト: 通常チャットで投稿IDを指定して依頼し、サイト専用キューに登録する。