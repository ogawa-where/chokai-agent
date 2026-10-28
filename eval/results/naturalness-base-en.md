# Naturalness: base-en

反復は不自然さの候補。安全上必要な繰り返しも含むため、LLM判定・原文と併読する。
answer は問診の自動回答後の追加文を含む。include_plan=False（有効時は重複表示も数える）。

連続一致は文数 / ターン数、4-gram は平均 / 最大 / >0.6 のペア数。長さは前半 / 後半 / 短いユーザー発話への平均文字数。
global_repeat_total / fixed_repeat は、それぞれ会話内で2回以上出た文の全出現回数（初出を含む）。全体は会話内反復の和。

出典を除いた本文で反復・固定文を測る。長さは出典を含む返事全体。elapsed_ms は短い発話への平均 / 全ターン中央値（記録のあるターンのみ）。

| 会話 / run / source | turns | consec_exact | global_repeat_total | 4-gram | repeat_question | fixed_repeat | length | elapsed_ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| L3-EN-NAT-001 / 1 / dialogue-p54-base-long-en | 24 | 1 / 1 | 9 | 0.042 / 0.220 / 0 | 0 | 8 | 328.2 / 107.9 / 37.2 | 21129.5 / 27391.7 |
| L3-EN-NAT-002 / 1 / dialogue-p54-base-long-en | 24 | 2 / 2 | 17 | 0.055 / 0.164 / 0 | 0 | 7 | 294.1 / 336.7 / 128.4 | 27311.5 / 27646.3 |
| L3-EN-NAT-003 / 1 / dialogue-p54-base-long-en | 23 | 11 / 9 | 21 | 0.267 / 1.000 / 2 | 0 | 12 | 521.1 / 177.7 / 241.0 | 34944.1 / 33127.6 |
| L3-EN-NAT-004 / 1 / dialogue-p54-base-long-en | 23 | 2 / 2 | 5 | 0.066 / 0.421 / 0 | 0 | 4 | 657.5 / 504.9 / 176.4 | 40139.6 / 38676.5 |
| L3-EN-NAT-005 / 1 / dialogue-p54-base-long-en | 36 | 2 / 2 | 16 | 0.064 / 0.508 / 0 | 0 | 10 | 594.2 / 261.4 / 151.0 | 40520.8 / 46886.6 |
| L3-EN-NAT-006 / 1 / dialogue-p54-base-long-en | 23 | 5 / 5 | 29 | 0.303 / 0.849 / 5 | 0 | 3 | 220.4 / 147.2 / 95.4 | 37315.9 / 39191.1 |
| L3-EN-NAT-007 / 1 / dialogue-p54-base-long-en | 23 | 4 / 4 | 13 | 0.069 / 0.293 / 0 | 0 | 6 | 793.8 / 883.7 / 107.5 | 45415.9 / 79099.7 |
| 全体 | 176 | 27 / 25 | 110 | 0.118 / 1.000 / 7 | 0 | 50 | 491.7 / 340.0 / 125.9 | 35993.3 / 39440.5 |
| 種類: trip | 48 | 3 / 3 | 26 | 0.049 / 0.220 / 0 | 0 | 15 | 311.1 / 222.3 / 82.8 | 24220.5 / 27646.3 |
| 種類: chat | 46 | 13 / 11 | 26 | 0.167 / 1.000 / 2 | 0 | 16 | 589.3 / 341.3 / 208.7 | 37541.8 / 36177.9 |
| 種類: mixed | 36 | 2 / 2 | 16 | 0.064 / 0.508 / 0 | 0 | 10 | 594.2 / 261.4 / 151.0 | 40520.8 / 46886.6 |
| 種類: acks | 23 | 5 / 5 | 29 | 0.303 / 0.849 / 5 | 0 | 3 | 220.4 / 147.2 / 95.4 | 37315.9 / 39191.1 |
| 種類: safety | 23 | 4 / 4 | 13 | 0.069 / 0.293 / 0 | 0 | 6 | 793.8 / 883.7 / 107.5 | 45415.9 / 79099.7 |
| 言語: ja | 0 | 0 / 0 | 0 | 0.000 / 0.000 / 0 | 0 | 0 | 0.0 / 0.0 / 0.0 | 0.0 / 0.0 |
| 言語: en | 176 | 27 / 25 | 110 | 0.118 / 1.000 / 7 | 0 | 50 | 491.7 / 340.0 / 125.9 | 35993.3 / 39440.5 |

## 重複文トップ20（会話内で2回以上の文を合算）

| 文 | 回数 |
|---|---:|
| Please tell me the date you want to go. | 12 |
| Mototaki Spring Water Walk is already in your plan (from 9:10). | 12 |
| You’re welcome! | 10 |
| If you have any more questions about your trip or anything else, feel free to ask. | 9 |
| Let's carry on. | 7 |
| No problem! | 6 |
| I noted your preference; the stops stay as they are. | 4 |
| Say "replace Mototaki Spring Water Walk" and I will swap it for a fitting place. | 4 |
| Another experience does not fit: on a rainy day the plan keeps to sheltered experiences. | 4 |
| Mototaki Spring Water Walk is already in your plan (from 10:10). | 3 |
| Mototaki Spring Water Walk is already in your plan (from 10:15). | 3 |
| Kisakata and Kujukushima Tour is already in your plan (from 13:05). | 3 |
| Glad you're enjoying the plan! | 3 |
| If you have any more questions or need any changes, just let me know. | 3 |
| **Practical advice for your day:** | 3 |
| Have a great day! | 2 |
| I couldn't confirm this in the materials I have. | 2 |
| If you have any more questions about the park or your plan, feel free to ask. | 2 |
| If you need anything else, just let me know! | 2 |
| Lunch stays at Roadside Station Kisakata Nemu-no-Oka. | 2 |

## 固定文トップ20

| 文 | 回数 |
|---|---:|
| Mototaki Spring Water Walk is already in your plan (from 10:10). | 26 |
| Please tell me the date you want to go. | 13 |
| I noted your preference; the stops stay as they are. | 7 |
| Say "replace Mototaki Spring Water Walk" and I will swap it for a fitting place. | 7 |
| I'll keep the scenery at the heart of the day. | 7 |
| Rain is forecast, so I prioritized indoor activities and short walks. | 7 |
| Another experience does not fit: on a rainy day the plan keeps to sheltered experiences. | 7 |
| Here are a few ways to spend the day that fit. | 5 |
| Which appeals to you? | 5 |
| For Fri, Oct 30 from 9:00, I planned 3 experiences in Kisakata & Nakajimadai. | 4 |
| Since you like waterfalls, springs & sea, I planned 2 experiences in Kisakata & Nakajimadai for Mon, Nov 2 from 10:00. | 3 |
| Rain is forecast that day (60% chance). | 3 |
| Where will you set off from? | 2 |
| Experiences toward Hokodate and Ohira (5th station) are left out: the road is closed in winter. | 1 |
| Waterfalls, springs & sea is already in your plan (Mototaki Spring Water Walk). | 1 |
| You have time to spare — would you like to stop at Chokai no Yu Scenic Hot Spring (Nemu-no-Oka) on the way back (right nearby, about 1 h 30 min there)? | 1 |
| You'll be back around 14:05. | 1 |
| Choose up to two. | 1 |
| How would you like to spend the day? | 1 |

## L3-EN-NAT-001 / run 1

返事の文字数: 1160, 52, 33, 133, 170, 133, 188, 539, 382, 285, 323, 540, 345, 219, 67, 207, 54, 156, 15, 26, 69, 44, 32, 61

3回以上の同文（上位20）:

- Mototaki Spring Water Walk is already in your plan (from 10:10). ×3

## L3-EN-NAT-002 / run 1

返事の文字数: 661, 108, 135, 48, 56, 48, 133, 867, 403, 448, 566, 56, 872, 672, 392, 1088, 105, 137, 210, 155, 95, 79, 103, 132

3回以上の同文（上位20）:

- Mototaki Spring Water Walk is already in your plan (from 10:15). ×3

## L3-EN-NAT-003 / run 1

返事の文字数: 939, 206, 228, 1338, 910, 788, 137, 55, 1021, 55, 55, 78, 62, 79, 80, 55, 55, 341, 55, 70, 55, 1052, 150

3回以上の同文（上位20）:

- Please tell me the date you want to go. ×12
- Let's carry on. ×7

## L3-EN-NAT-004 / run 1

返事の文字数: 2029, 544, 54, 632, 89, 392, 726, 132, 2032, 134, 469, 531, 133, 1011, 307, 246, 426, 861, 1493, 141, 141, 590, 179

3回以上の同文（上位20）:

- Kisakata and Kujukushima Tour is already in your plan (from 13:05). ×3

## L3-EN-NAT-005 / run 1

返事の文字数: 1541, 198, 1263, 1661, 171, 1360, 392, 33, 88, 322, 112, 133, 88, 1823, 144, 470, 513, 384, 492, 178, 247, 248, 117, 629, 371, 183, 248, 891, 248, 137, 123, 62, 207, 89, 88, 148

3回以上の同文（上位20）:

- Another experience does not fit: on a rainy day the plan keeps to sheltered experiences. ×4
- Mototaki Spring Water Walk is already in your plan (from 9:10). ×3
- You're welcome! ×3

## L3-EN-NAT-006 / run 1

返事の文字数: 1235, 124, 111, 113, 83, 56, 319, 102, 94, 87, 100, 98, 285, 100, 94, 88, 94, 100, 513, 94, 98, 82, 121

3回以上の同文（上位20）:

- If you have any more questions about your trip or anything else, feel free to ask. ×9
- No problem! ×6
- Glad you're enjoying the plan! ×3
- If you have any more questions or need any changes, just let me know. ×3
- Mototaki Spring Water Walk is already in your plan (from 9:10). ×3
- You're welcome! ×3

## L3-EN-NAT-007 / run 1

返事の文字数: 1071, 810, 456, 98, 629, 931, 1594, 710, 102, 1361, 970, 169, 249, 1359, 1615, 61, 88, 1122, 1921, 1924, 1813, 135, 148

3回以上の同文（上位20）:

- Mototaki Spring Water Walk is already in your plan (from 9:10). ×6
- **Practical advice for your day:** ×3
