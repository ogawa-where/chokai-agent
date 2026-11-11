#!/usr/bin/env bash
# 画面をビルドして /var/www/chokai-agent/dist に置く（研究室の手順書 1.1）。sudo が要るのはコピーだけ。
set -euo pipefail
cd "$(dirname "$0")/../frontend"
npm run build
echo "==> ビルド済み。次を実行してください（sudo が要ります）："
echo "sudo mkdir -p /var/www/chokai-agent && sudo rm -rf /var/www/chokai-agent/dist && sudo cp -r $(pwd)/dist /var/www/chokai-agent/dist && sudo chown -R root:root /var/www/chokai-agent"
