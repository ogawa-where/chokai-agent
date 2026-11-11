# qilin（172.28.208.117）を2台目の AI サーバにする手順

構成：画面・backend・DB は mafu に1つ。AI（vLLM、Qwen3.8 27B）を mafu と qilin の2台で動かし、
mafu の backend が空いている方へ振り分ける（片方が落ちても、もう片方で動き続ける）。
qilin は mafu からの 8000 番だけを受ける。

```
mafu (172.28.208.113)                         qilin (172.28.208.117)
  backend ──┬── vllm (mafu の GPU)              vllm :8000 (qilin の GPU)
            └──────────── HTTP :8000 ─────────▶  ※ mafu からだけ受ける（iptables）
```

## 1. 前提の確認（qilin で）

```bash
nvidia-smi                                   # GPU が見える（3090 Ti 24GB）
docker run --rm --gpus all ubuntu nvidia-smi # docker から GPU が見える（見えなければ nvidia-container-toolkit を入れる）
docker compose version                       # v2
```

## 2. ファイルとモデルを用意する（qilin で）

```bash
mkdir -p ~/apps/chokai-vllm && cd ~/apps/chokai-vllm
# mafu の deploy/qilin/compose.yaml をこのディレクトリへコピーする（scp でも USB でもよい）
scp haruka@172.28.208.113:~/apps/chokai-agent/deploy/qilin/compose.yaml .
```

モデル（約20GB）は、mafu からコピーするのが速い（qilin から外へ出られるなら初回起動で自動ダウンロードでもよい）：

```bash
mkdir -p ~/.cache/huggingface/hub
rsync -a --info=progress2 haruka@172.28.208.113:~/.cache/huggingface/hub/models--cyankiwi--Qwen3.8-27B-AWQ-INT4 ~/.cache/huggingface/hub/
```

（mafu の iptables は ssh の受信を許しているので、qilin から mafu への scp / rsync は通る。）

## 3. 起動する（qilin で）

```bash
cd ~/apps/chokai-vllm
docker compose up -d
docker compose logs -f vllm      # 「Application startup complete」まで数分（初回はさらに長い）
curl -s http://127.0.0.1:8000/v1/models | head -c 200   # cyankiwi/Qwen3.8-27B-AWQ-INT4 が出れば OK
```

`network_mode: host` で動かしている（docker の ports で公開すると iptables の INPUT を通らず、規則で絞れないため）。

## 4. iptables で mafu からだけ受ける（qilin で、sudo）

```bash
# いまのルールを確認（INPUT の既定が DROP か）
sudo iptables -S INPUT | head

# 即時：mafu からの 8000 番だけ許可
sudo iptables -A INPUT -p tcp -s 172.28.208.113 --dport 8000 -j ACCEPT

# 再起動後も残す：研究室の起動スクリプトの「ルールを追加」の行の直後に足す（mafu と同じ型のとき）
sudo sed -i '/^#（以下に、ルールを追加）/a\
## 体験ガイドAI：mafu (172.28.208.113) からの vLLM 8000 番だけ受ける（2026-11-01）\
iptables -A INPUT -p tcp -s 172.28.208.113 --dport 8000 -j ACCEPT' /etc/init.d/my_iptables_on.sh
sudo grep -n "dport 8000" /etc/init.d/my_iptables_on.sh
```

INPUT の既定が ACCEPT の場合（研究室の型でない場合）は、許可のあとに他からの 8000 番を落とす行も足す：
`sudo iptables -A INPUT -p tcp --dport 8000 -j DROP`

## 5. mafu から届くか確かめる（mafu で。sudo 不要）

```bash
docker run --rm --network chokai-agent_default curlimages/curl:8.10.1 -s -m 10 http://172.28.208.117:8000/v1/models | head -c 200
```

モデル名が返れば、backend のコンテナから qilin に届いている。届いたら知らせる（backend の振り分けを有効にする：mafu の `.env` に
`VLLM_EXTRA_BASE_URLS=http://172.28.208.117:8000/v1` を足し、`./deploy/update.sh backend`）。

## 6. 運用

- qilin の vLLM を止める：`cd ~/apps/chokai-vllm && docker compose down`（mafu だけで動き続ける）
- 管理画面のモデル切り替え（くわしい／はやい）は mafu の vLLM だけが対象。実験中は「くわしい」固定なので、qilin も同じ 27B のままにする。
- 状態：`docker compose ps`、`nvidia-smi`、`docker compose logs --tail 50 vllm`
