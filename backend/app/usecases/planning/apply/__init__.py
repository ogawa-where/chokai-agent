"""読んだ結果を状態（PlanState）へ当てる。write・run は import しない。

apply_args・args_context   LLM の引数を発話と照合して状態へ当てる本体と、その段が共有する文脈
apply_party・condition_phrases   人数・同行者・車・安全条件の語と、自然文の条件の読み取り
preferences         操作（PlanAction）を状態へ当てる。嗜好の更新の式と反応の規則表
intake_answer・stay   聞き取りの自由な答えと、滞在の長さの答えを状態へ当てる
restore             外した体験を候補に戻す
"""
