"""回答の生成まわりでモデルに渡す指示（検索上限・書き直し・裏取り・検索なしの注記）。"""
from __future__ import annotations

BUDGET_TOOL_MESSAGE = (
    "検索の上限に達したため、この呼び出しは実行されませんでした。追加の検索はできません。"
)

# 検索上限でツールを実行しなかったときの ToolMessage。日本語だけだと、英語の答えの末尾に日本語の「検索の上限に達したため…」を
# 写してしまう（実 LLM 確認）。英語の発話のターンは英語で、内部事情なので答えに書かないことも添える
BUDGET_TOOL_MESSAGE_EN = (
    "This call was not executed because the search limit was reached. No more searches are possible. "
    "(Internal note: do not mention this to the user.)"
)

BUDGET_INSTRUCTION = (
    "これ以上の検索はできません。ここまでのツール結果だけを根拠に、出典（編・見出し）を添えて"
    "回答してください。確認できなかった点は「手元の資料では確認できませんでした」と述べ、"
    "推測で補わないでください。検索上限・予算などの内部事情は利用者に説明せず、質問への回答から始めてください。"
)

BUDGET_INSTRUCTION_EN = (
    "No more searches are possible. Answer in the user's language using only the tool results so far, "
    "with citations (編名 > 見出し). For unconfirmed points, say \"I couldn't confirm this in the materials I have\"; "
    "do not fill gaps with guesses. Do not mention internal search limits or budgets; start with the answer."
)

# 21編 §17: 照合に落ちた本文の書き直し（LLM 1回。温度0・短い出力枠）
REWRITE_INSTRUCTION = (
    "あなたは観光案内の回答の校正係です。下の「回答文」を、「指摘」の箇所だけ直して書き直してください。"
    "指摘の無い文と出典の表記はそのまま残す。新しい事実・数値・電話番号・施設名を足さない。"
    "言い切りは「〜と記載されています」の形にし、一次情報での確認を促す。削るよう指摘された記述は削る。"
    "回答文と同じ言語で書く。書き直した回答文だけを出力する（前置きや説明は書かない）。"
)

POST_PLAN_INSTRUCTION = (
    "これ以上の検索はできません。プランの説明は画面に表示済みなので書かないでください。"
    "聞かれた事実だけを、ここまでの検索結果を根拠に出典（編名 > 見出し）を添えて1〜2文で答えてください。"
    "見つからなければ「手元の資料では確認できませんでした」と書いてください。"
)

RECHECK_INSTRUCTION = (
    "直前の回答の次の文では「手元の資料で確認できない」としていましたが、追加の検索結果（直前のツール結果）があります。\n"
    "{numbered}\n"
    "これまでのツール結果と追加の結果にその点の答えがあれば、その文の代わりに入れる文を、出典（編名 > 見出し）を"
    "添えて元の文と同じ言語で書いてください。答えが無い文は書かない。ほかの文は書かない（回答全体を書き直さない）。"
    "回答のほかの文にすでにある事実は繰り返さない。追加の結果でも答えが無かった点は、"
    "代わりの文の中でも「手元の資料では確認できませんでした」と残す（確認できなかった点を消さない）。"
    "形式は1つにつき1行「[番号] 代わりの文」。前置きや説明は書かない。これ以上の検索はできません。"
)

SCOPE_NOTE_INSTRUCTION = (
    "検索は実行していません。ナレッジを参照していない以上、鳥海国定公園に関する事実"
    "（数値・日付・料金・電話番号・施設名・出典）を書いてはいけません。"
    "挨拶・雑談・お礼には短く自然に応じ、同じ締め・申し出を繰り返さない。案内の範囲は公園と無関係な質問にだけ1文で伝える。"
    "鳥海国定公園に関わる可能性のある質問だった場合は、ここで答えず search_knowledge を呼び直してください。"
)
