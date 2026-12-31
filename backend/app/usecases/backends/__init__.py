"""外部のモデル（LLM・音声認識）への接続と、同時実行の制御。

- llm_pool.py     vLLM の接続先の選択と、プロセス内の負荷・死活
- llm_profile.py  モデルの状態と切り替え
- chat_limit.py   利用者ごとの重複防止と、生成枠の FIFO 待ち行列
- voice.py        音声入力の中継と利用制限
"""
