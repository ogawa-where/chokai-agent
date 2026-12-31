"""計画エンジンと plan_day。LLM を使わない決定的な 1 日プランの組み立てと、
その前後で発話を読み・状態へ当て・文章にする部分。

下から上へ、5 つのサブパッケージが一方向に積み重なる（上は下を import してよいが、下は上を import しない。
planning の内部のモジュール同士は、関数の中の import も含めて循環が 0。tests/architecture/test_layering.py が検査する）。
planning の外では dialogue・answers・geo と相互に使い合う（理由と読み込みの扱いは usecases/__init__.py）:

  core/   データの型・暦・候補の組み立て・検証（assemble・gates・verify）。発話も状態の書き換えも知らない。
  read/   発話を読む純粋な関数（地名・関心・日付・直しの依頼など）。状態を書き換えない。
  apply/  読んだ結果を状態へ当てる（条件・好み・出発地・聞き取りの答え）。
  write/  状態から文章・カード・問いを作る（render・答えの文・聞き取りの問い）。
  run/    プランを組んで返す段と入口（engine.plan・直しの実行・plan_day の本体 run_plan_day）。

読む順: まず run/run_plan_day.py（段の一覧）→ 各段が呼ぶ run/ の他のファイル → 下のサブパッケージ。
外のモジュールは、使う名前を各モジュールから直接 import する（再公開の入口は置かない）。
"""
