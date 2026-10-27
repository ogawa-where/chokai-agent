#!/bin/bash
# LAN 内の開発用自己署名証明書。音声入力に必要な HTTPS 用。
set -euo pipefail
cd "$(dirname "$0")/.."
command -v openssl >/dev/null
mkdir -p data/certs
umask 077
san='DNS:localhost,IP:127.0.0.1'
for name in $(hostname -I) "$@"; do
    if [[ "$name" =~ ^([0-9]{1,3}\.){3}[0-9]{1,3}$ ]]; then
        san+=",IP:$name"
    elif [[ "$name" =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ ]]; then
        san+=",DNS:$name"
    elif [[ "$name" == *:* ]]; then
        # hostname -I の IPv6 は対象外。
        continue
    else
        echo "不正な追加名: $name" >&2
        exit 1
    fi
done
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
    -days 825 -subj '/CN=localhost' -addext "subjectAltName=$san" \
    -keyout data/certs/server.key -out data/certs/server.crt
chmod 600 data/certs/server.key
chmod 644 data/certs/server.crt
echo '作成完了。frontend を再作成し、端末で証明書を信頼して https://<LAN IP>:5443 を開いてください。'
