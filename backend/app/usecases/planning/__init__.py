"""計画エンジン（docs/21_stage2_design.md §3〜§6）。LLM を使わない、決定的な1日プランの組み立て。

plan_day（`/chat` からプランを組む経路）の部分は、依存の向きを 下 → 中 → 上 に揃えてある（下が上を import しない）。
  下: turn_args・evidence・*_mentions・name_match・request_kind・day_shape・date_proposals（データの型と、発話を読む純粋な関数）
  中: apply_args・apply_party・value_answers・intake_turn・answer_text・plan_summary・edit_reply（状態への適用と文章化）
  上: plan_readers・run_plan_day・shown_plan_stages・plan_build_stages（組み立て。入口は usecases/plan_day.py）
上を呼び戻す箇所（intake_turn → run_plan_day など）は、循環を避けるため関数の中で import している。
"""

from app.usecases.planning import legacy

legacy.install()  # 暫定：旧モジュール名の import を、いまの場所へ向ける（legacy.py の先頭に理由）
