#!/bin/sh
# nginx の公式イメージは、起動時に /docker-entrypoint.d/ のスクリプトを番号順に実行する（frontend/Dockerfile で置く）。
# このスクリプトは、証明書がそろった場合だけ HTTPS を有効にする。
set -eu
if [ -f /etc/nginx/certs/server.crt ] && [ -f /etc/nginx/certs/server.key ]; then
    cp /etc/nginx/templates-off/https.conf /etc/nginx/conf.d/https.conf
    echo 'chokai: HTTPS enabled'
else
    rm -f /etc/nginx/conf.d/https.conf
    echo 'chokai: HTTPS off (certificate files absent)'
fi
