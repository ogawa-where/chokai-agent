# 計画41 問いの書き手（実モデル cyankiwi/Qwen3.8-27B-AWQ-INT4、温度 0.7）

## ja

- 場面 94、LLM の文を採用 90（96%）、落ちた理由 {'id': 4}
- 選び直し（コードの第一候補と違う候補）0、「今組む」35
- 候補の数 {1: 90, 2: 4}、選ばれた候補 {'none': 35, 'effort': 40, 'rain': 9, 'repeat': 1, 'booking': 4, 'walk': 1}
- 文の種類 14/90（コードの文 19/94）、時間 中央値 782ms・最大 1416ms

| 候補 | コードの文 | エージェントの文 |
|---|---|---|
| none | 9月15日（水）は雨の予報（降水確率70%）です。屋内中心で組みますか、それとも雨でも外を歩きますか？ |  |
| effort | 歩く量によって入る体験が変わるため、歩くのはどのくらいがよいですか？ | 歩く量によって入る体験が変わるため、歩くのはどのくらいがよいですか？ |
| rain | 1月15日（金）は雨の予報（降水確率70%）です。屋内中心で組みますか、それとも雨でも外を歩きますか？ | 1月15日（金）は雨の予報（降水確率70%）です。屋内中心で組みますか、それとも雨でも外を歩きますか？ |
| repeat | 前回のプランでは象潟・九十九島 周遊を入れていました。今回は別の場所を中心にしますか？ | 前回のプランでは象潟・九十九島 周遊を入れていました。今回は別の場所を中心にしますか？ |
| booking | 乗馬体験（ゆり高原ホースパーク）は予約が必要です。予約して行けそうですか？ | 乗馬体験（ゆり高原ホースパーク）は予約が必要です。予約して中心の体験に行くか、予約不要の体験に替えますか？ |
| walk | 小さなお子さんと一緒なので、歩くのは らく な体験だけにしますか？少し歩く体験も入れてよいですか？ | 小さなお子さんと一緒なので、歩くのは らく な体験だけにしますか？少し歩く体験も入れてよいですか？ |

## en

- 場面 94、LLM の文を採用 91（97%）、落ちた理由 {'options': 3}
- 選び直し（コードの第一候補と違う候補）0、「今組む」41
- 候補の数 {1: 90, 2: 4}、選ばれた候補 {'none': 41, 'effort': 40, 'rain': 6, 'booking': 4}
- 文の種類 9/91（コードの文 19/94）、時間 中央値 740ms・最大 1106ms

| 候補 | コードの文 | エージェントの文 |
|---|---|---|
| none | Rain is forecast for Wed, Sep 15 (70% chance). Shall I keep it mostly indoors, or would you still like to walk outside? |  |
| effort | Walking preferences change the experiences in your plan. How much walking would you like? | Walking preferences change the experiences in your plan. How much walking would you like? |
| rain | Rain is forecast for Sat, May 15 (70% chance). Shall I keep it mostly indoors, or would you still like to walk outside? | Rain is forecast for Sat, May 15 (70% chance). Shall I keep it mostly indoors, or would you still like to walk outside? |
| booking | Horse Riding Experience (Yuri Kogen Horse Park) needs a reservation. Will you be able to book it? | Horse Riding Experience (Yuri Kogen Horse Park) needs a reservation. Will you be able to book it? |

