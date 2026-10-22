#!/usr/bin/env bash
# 実行場所: 開発プロジェクトのルート
set -euo pipefail

if [[ ! -f "docs/beech-thinking-animation.md" || ! -f "prompts/CODEX_EXEC_PROMPT.md" ]]; then
  echo "エラー: プロジェクトのルートに docs/ と prompts/ をコピーしてから実行してください。" >&2
  exit 1
fi

if ! command -v codex >/dev/null 2>&1; then
  echo "エラー: codex CLI が見つかりません。インストール・認証を確認してください。" >&2
  exit 1
fi

printf '実行ディレクトリ: %s
' "$PWD"
printf '注意: 作業中の変更を確認してください。Codex にワークスペース内での編集を許可します。
'

codex exec --sandbox workspace-write "$(cat prompts/CODEX_EXEC_PROMPT.md)"
