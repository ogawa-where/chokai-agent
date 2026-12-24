"""core: データの型・暦・候補の組み立て・検証。planning の最下層で、発話も状態の書き換えも文章も知らない。

  turn_args    plan_day の引数のモデル・スキーマ・PlanTurn（1 ターンの入出力）
  dates        日付・時刻・祝日・日の出日の入り・期間の語句の読み取りと表示
  plan_context 1 回の計画の入力（PlanContext）と、状態の問い合わせの小さな道具
  scoring・gates・lunch・assemble・peak・verify   候補の採点・ゲート・昼の選択・組み立て・再検証
  origin・out_of_area・travel   出発地・圏外の判定・移動時間
  plan_view    プランの行（slots）を読む小さな道具と、直しの前後の説明
  progress・templates   段の進捗の記録・注意の定型文

import してよい先: planning/core の中、app.catalog・app.schemas・app.usecases.i18n など planning の外。
planning の他のサブパッケージ（read・apply・write・run）は import しない。
"""
