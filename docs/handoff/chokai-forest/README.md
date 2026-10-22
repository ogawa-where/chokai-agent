# Chokai Forest — 思考中アニメーション引き継ぎセット

鳥海国定公園AIエージェントのチャット画面に表示する「ブナの木から葉が風に舞う」小型アニメーションの実装・引き継ぎパッケージです。

## このZIPに含まれるもの

| パス | 内容 |
|---|---|
| `docs/beech-thinking-animation.md` | デザイン・動作・技術要件のマスター仕様 |
| `docs/state-mapping.md` | エージェントの実際の状態とアニメーションの対応 |
| `docs/visual-qa-checklist.md` | デザイン・実装の確認項目 |
| `prompts/CODEX_EXEC_PROMPT.md` | Codex exec に渡す実装依頼 |
| `prompts/CLAUDE_CODE_INTEGRATION_PROMPT.md` | Claude Code に渡す統合依頼 |
| `scripts/run_codex_exec.sh` | Codex exec の実行補助（プロジェクトルートで実行） |
| `demo/index.html` | 独立して開けるチャット画面風プレビュー |
| `demo/chokai-forest.js` | プレビュー用の依存ライブラリなしのアニメーション参考実装 |
| `assets/beech-static.svg` | 動きを抑える設定向けの静止版イメージ（参考） |

## 最初にデザインを確認

`demo/index.html` をブラウザで開くと「待機・検索・整理・回答中・完了」の動きが比較できます。ブラウザによってはローカルファイルの JavaScript module 制限があります。その場合は展開先で以下を実行してください。

```bash
python3 -m http.server 8000
# http://localhost:8000/demo/ を開く
```

このデモはデザイン意図を示す**リファレンス**であり、現在のプロジェクトに適合する完成コンポーネントではありません。実際の鳥海山麓のブナの厳密な形態を示すものでもありません。

## おすすめの引き継ぎ手順

1. 開発中の変更を退避・コミットするか、新しいブランチ / worktree を作る。
2. このフォルダの `docs/`、`prompts/`、`scripts/`、`demo/`、`assets/` を開発リポジトリにコピーする。
3. `docs/beech-thinking-animation.md` を読み、必要ならデザイントークンだけ調整する。
4. プロジェクトルートで次を実行する。

```bash
bash scripts/run_codex_exec.sh
```

上のコマンドは Codex CLI がインストール・認証済みであることを前提とします。`codex` が利用できない場合は、`prompts/CODEX_EXEC_PROMPT.md` を手動で Codex に渡してください。

5. Codex が独立したコンポーネントとそのデモを実装したら、見た目と動作をレビューする。
6. Claude Code に `prompts/CLAUDE_CODE_INTEGRATION_PROMPT.md` を渡し、チャット本体との統合を依頼する。

## 役割分担

- **Codex:** コンポーネントの実装、状態別アニメーション、デモ、テスト。原則としてチャット本体には未接続の状態にする。
- **Claude Code:** 実際のAIイベントと接続、既存UIと統合、完成後の状態管理とテスト。

同じワークツリー内の同じファイルを、Codex と Claude Code に同時編集させないでください。

## 重要な設計条件

- 既存のチャット本文を邪魔しない。目安は **160 × 100px**、背景は透明。
- 木を主役にしすぎない。木は静かに、葉だけ風・重力・回転で自由に動く。
- 検索は葉の分散、整理は風向きの収束、回答完了は静かな着地。
- 本当に取得できるAIの状態のみ反映し、内部思考や進捗率を捏造しない。
- `prefers-reduced-motion`、非表示時の停止、ダークモードへの対応を考慮する。

## ライセンスと利用

このパッケージのオリジナルテキストとサンプルコードは、プロジェクトでの編集・組み込みを想定して作成しています。外部の画像・フォント・ライブラリ素材は同梱していません。
