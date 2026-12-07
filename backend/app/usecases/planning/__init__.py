"""計画エンジンと plan_day（docs/21_stage2_design.md §3〜§7）。LLM を使わない決定的な 1 日プランの組み立てと、
その前後で発話を読み・状態へ当て・文章にする部分。

下から上へ、5 つのサブパッケージが一方向に積み重なる（上は下を import してよいが、下は上を import しない。
planning 内の循環は 0。tests/test_layering.py が向きを検査する）:

  core/   データの型・暦・候補の組み立て・検証（assemble・gates・verify）。発話も状態の書き換えも知らない。
  read/   発話を読む純粋な関数（地名・関心・日付・直しの依頼など）。状態を書き換えない。
  apply/  読んだ結果を状態へ当てる（条件・好み・出発地・聞き取りの答え）。
  write/  状態から文章・カード・問いを作る（render・答えの文・聞き取りの問い）。
  run/    プランを組んで返す段と入口（engine.plan・直しの実行・plan_day の本体 run_plan_day）。

読む順: まず run/run_plan_day.py（段の一覧）→ 各段が呼ぶ run/ の他のファイル → 下のサブパッケージ。
外のモジュールの入口は `usecases/plan_day.py`（plan_day ツールの API の再公開）と、各モジュールの直接 import。

legacy.py は暫定の別名表。chat_turn などが整理前のモジュール名で import している間だけ、それらの名前を
いまの場所へ向ける。該当のモジュールを新しい import に直したら、legacy.py と下の 2 行を消す。
"""
from app.usecases.planning import legacy

legacy.install()
