# 計画50 音声認識モデルの比較（CPU int8・8スレッド・beam 1・VAD、2026-10-27）

合成音声：日本語10文×VOICEVOX 2声（ずんだもん・青山龍星）、英語5文×piper 2声（lessac・alan）。clean＝WAV、opus＝WebM/Opus 32kbps に変換して戻したもの（Chrome の録音に近い）。CER/WER は句読点と空白を除いて計算。地名の的中は正解文に含まれる固有名詞（JA_NAMES＋五合目・九十九島）が書き起こしにそのまま現れた割合。Hallucinations は無音・小さな雑音（各3秒）で文字が出た数。台本は .superpowers/sdd/2026-10-28-50-voice-input/。

| Model | Mode | Condition | Lang | CER/WER | Name hit | Mean s | Max s | RTF | 4–6s latency | Cores | Hallucinations |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| kotoba-whisper-v2.0-faster | none | clean | ja | 0.176 | 0.250 | 3.864 | 4.083 | 0.996 | 3.917 | 8.021 | 0/2 |
| kotoba-whisper-v2.0-faster | none | clean | en | 1.000 | 0.000 | 4.085 | 4.697 | 1.169 | — | 7.913 | 0/2 |
| kotoba-whisper-v2.0-faster | none | opus | ja | 0.212 | 0.219 | 3.855 | 5.603 | 0.988 | 3.974 | 7.856 | 0/2 |
| kotoba-whisper-v2.0-faster | none | opus | en | 1.000 | 0.000 | 3.855 | 6.696 | 1.105 | — | 7.860 | 0/2 |
| kotoba-whisper-v2.0-faster | prompt | clean | ja | 1.000 | 0.000 | 3.938 | 4.168 | 1.018 | 3.925 | 7.873 | 0/2 |
| kotoba-whisper-v2.0-faster | prompt | clean | en | 1.000 | 0.000 | 4.273 | 5.736 | 1.225 | — | 7.687 | 0/2 |
| kotoba-whisper-v2.0-faster | prompt | opus | ja | 1.000 | 0.000 | 3.878 | 4.201 | 1.002 | 3.888 | 7.930 | 0/2 |
| kotoba-whisper-v2.0-faster | prompt | opus | en | 1.000 | 0.000 | 4.090 | 4.146 | 1.170 | — | 7.814 | 0/2 |
| kotoba-whisper-v2.0-faster | hotwords | clean | ja | 1.000 | 0.000 | 3.127 | 3.926 | 0.809 | 3.226 | 8.217 | 0/2 |
| kotoba-whisper-v2.0-faster | hotwords | clean | en | 1.000 | 0.000 | 4.109 | 4.422 | 1.177 | — | 7.761 | 0/2 |
| kotoba-whisper-v2.0-faster | hotwords | opus | ja | 1.000 | 0.000 | 2.979 | 3.854 | 0.773 | 2.797 | 8.285 | 0/2 |
| kotoba-whisper-v2.0-faster | hotwords | opus | en | 1.000 | 0.000 | 2.345 | 2.636 | 0.673 | — | 8.545 | 0/2 |
| faster-whisper-small | none | clean | ja | 0.210 | 0.188 | 0.728 | 0.978 | 0.188 | 0.732 | 10.608 | 0/2 |
| faster-whisper-small | none | clean | en | 0.184 | 0.250 | 0.736 | 0.870 | 0.210 | — | 10.339 | 0/2 |
| faster-whisper-small | none | opus | ja | 0.221 | 0.188 | 0.838 | 0.961 | 0.216 | 0.846 | 10.177 | 0/2 |
| faster-whisper-small | none | opus | en | 0.214 | 0.188 | 0.674 | 0.855 | 0.193 | — | 10.566 | 0/2 |
| faster-whisper-small | prompt | clean | ja | 0.136 | 0.500 | 1.207 | 6.895 | 0.299 | 1.728 | 9.441 | 0/2 |
| faster-whisper-small | prompt | clean | en | 0.020 | 1.000 | 0.826 | 0.911 | 0.236 | — | 10.042 | 0/2 |
| faster-whisper-small | prompt | opus | ja | 0.150 | 0.531 | 0.853 | 1.093 | 0.220 | 0.870 | 10.191 | 0/2 |
| faster-whisper-small | prompt | opus | en | 0.020 | 1.000 | 0.746 | 0.885 | 0.213 | — | 10.302 | 0/2 |
| faster-whisper-small | hotwords | clean | ja | 0.143 | 0.562 | 0.858 | 1.086 | 0.221 | 0.856 | 10.191 | 0/2 |
| faster-whisper-small | hotwords | clean | en | 0.031 | 0.938 | 0.793 | 0.922 | 0.228 | — | 10.160 | 0/2 |
| faster-whisper-small | hotwords | opus | ja | 0.134 | 0.594 | 0.840 | 1.201 | 0.216 | 0.875 | 10.217 | 0/2 |
| faster-whisper-small | hotwords | opus | en | 0.031 | 0.938 | 0.803 | 0.947 | 0.229 | — | 10.122 | 0/2 |
| faster-whisper-medium | none | clean | ja | 0.205 | 0.250 | 2.357 | 3.009 | 0.609 | 2.354 | 8.790 | 0/2 |
| faster-whisper-medium | none | clean | en | 0.153 | 0.312 | 2.096 | 2.736 | 0.597 | — | 8.841 | 0/2 |
| faster-whisper-medium | none | opus | ja | 0.208 | 0.219 | 2.247 | 3.148 | 0.575 | 2.513 | 8.811 | 0/2 |
| faster-whisper-medium | none | opus | en | 0.143 | 0.250 | 1.758 | 2.605 | 0.501 | — | 8.989 | 0/2 |
| faster-whisper-medium | prompt | clean | ja | 0.080 | 0.719 | 2.479 | 3.229 | 0.635 | 2.586 | 8.748 | 0/2 |
| faster-whisper-medium | prompt | clean | en | 0.000 | 1.000 | 2.492 | 2.963 | 0.714 | — | 8.672 | 0/2 |
| faster-whisper-medium | prompt | opus | ja | 0.080 | 0.719 | 2.364 | 3.240 | 0.608 | 2.394 | 8.770 | 0/2 |
| faster-whisper-medium | prompt | opus | en | 0.000 | 1.000 | 2.144 | 3.040 | 0.615 | — | 8.817 | 0/2 |
| faster-whisper-medium | hotwords | clean | ja | 0.087 | 0.625 | 1.866 | 2.320 | 0.480 | 1.918 | 9.004 | 0/2 |
| faster-whisper-medium | hotwords | clean | en | 0.010 | 0.938 | 2.173 | 2.949 | 0.619 | — | 8.784 | 0/2 |
| faster-whisper-medium | hotwords | opus | ja | 0.078 | 0.688 | 1.823 | 1.942 | 0.469 | 1.871 | 9.034 | 0/2 |
| faster-whisper-medium | hotwords | opus | en | 0.010 | 0.938 | 1.627 | 1.707 | 0.465 | — | 9.065 | 0/2 |
| faster-whisper-large-v3-turbo | none | clean | ja | 0.154 | 0.250 | 2.340 | 3.441 | 0.605 | 2.280 | 8.866 | 0/2 |
| faster-whisper-large-v3-turbo | none | clean | en | 0.173 | 0.188 | 2.263 | 2.327 | 0.647 | — | 8.950 | 0/2 |
| faster-whisper-large-v3-turbo | none | opus | ja | 0.181 | 0.188 | 2.224 | 2.333 | 0.575 | 2.211 | 8.937 | 0/2 |
| faster-whisper-large-v3-turbo | none | opus | en | 0.153 | 0.250 | 2.247 | 2.362 | 0.642 | — | 8.928 | 0/2 |
| faster-whisper-large-v3-turbo | prompt | clean | ja | 0.083 | 0.594 | 2.261 | 2.443 | 0.584 | 2.276 | 8.904 | 0/2 |
| faster-whisper-large-v3-turbo | prompt | clean | en | 0.020 | 0.875 | 2.182 | 2.310 | 0.624 | — | 8.991 | 0/2 |
| faster-whisper-large-v3-turbo | prompt | opus | ja | 0.071 | 0.656 | 2.301 | 3.164 | 0.596 | 2.224 | 8.873 | 0/2 |
| faster-whisper-large-v3-turbo | prompt | opus | en | 0.041 | 0.812 | 2.441 | 3.508 | 0.698 | — | 8.717 | 0/2 |
| faster-whisper-large-v3-turbo | hotwords | clean | ja | 0.076 | 0.625 | 2.786 | 4.042 | 0.724 | 2.539 | 8.506 | 0/2 |
| faster-whisper-large-v3-turbo | hotwords | clean | en | 0.051 | 0.750 | 2.251 | 2.466 | 0.644 | — | 8.890 | 0/2 |
| faster-whisper-large-v3-turbo | hotwords | opus | ja | 0.076 | 0.656 | 4.013 | 4.110 | 1.036 | 4.045 | 7.942 | 0/2 |
| faster-whisper-large-v3-turbo | hotwords | opus | en | 0.051 | 0.750 | 3.858 | 4.079 | 1.103 | — | 7.976 | 0/2 |

## 本番のコンテナ（medium・初期プロンプト）での往復（WAV 30本、backend を通さず stt に直接）

- 8 スレッド：平均 2.72 秒、4〜6 秒の発話 3.07 秒
- 12 スレッド：平均 2.60 秒、最大 3.00 秒、4〜6 秒の発話 2.73 秒（採用）
- 常駐メモリ 約1.9GB
