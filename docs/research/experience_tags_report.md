# 計画32 タグ付け下書き 作業報告

76件をレコードと08編に照合し、所属ナラティブの12編§6ノードを確認して1件ずつ判断。人の確認は未実施。

作成ファイル：experience_tags.json、narratives.json（chokai_knowledge/data/）。
scripts/：experience_tag_rules.py、check_experience_tags.py、experience_tags_alpha.py、make_experience_review_sheets.py。
backend/tests/test_experience_tags_data.py。docs/research/：レビューCSV2本（各456行・BOM付）、coding_guide、本報告。

| 次元 | 0 | 1 | 2 |
| --- | ---: | ---: | ---: |
| view | 25 | 33 | 18 |
| learn | 40 | 25 | 11 |
| move | 22 | 26 | 28 |
| rest | 65 | 8 | 3 |
| local | 55 | 7 | 14 |
| unique | 3 | 60 | 13 |

非ゼロ246判断の由来：rule 94、llm 110、rule+llm 42。0を含む全456判断では94／320／42。
sourceは規則値をそのまま残すとrule、規則値を内容から変更するとrule+llm、それ以外はllm。
規則の下方修正：ACT-1004 move 2→1（車道終点から徒歩約20分の宿泊）、ACT-1005 move 1→0（宿泊自体）。

例（値の順は view / learn / move / rest / local / unique）：
- ACT-0106: 2/1/1/1/0/2
  ja: 遊歩道を歩いて元滝伏流水へ向かいます。苔むした岩肌から水が染み出します。
  en: Follow the trail to Mototaki spring. Water seeps from moss-covered rock.
- ACT-0101: 1/0/2/0/0/1
  ja: 鉾立から新山を往復します。御浜を経て山頂へ登ります。
  en: Walk from Hokodate to Shinzan and back. Climb via Ohama to the summit.
- ACT-1002: 2/0/0/2/0/1
  ja: 眺海の湯で温泉に入ります。日本海と鳥海山を望めます。
  en: Soak in Chokai no Yu. Enjoy views of the Sea of Japan and Mount Chokai.
- ACT-0804: 1/1/0/0/2/2
  ja: 杉沢熊野神社で杉沢比山を鑑賞します。修験に由来する芸能にふれます。
  en: Watch Sugisawa Hiyama at Sugisawa Kumano Shrine. Encounter performing arts rooted in mountain ascetic practice.
- ACT-0904: 0/2/0/0/0/1
  ja: 鉾立ビジターセンターの展示を見学します。ジオパークについて学ぶ拠点です。
  en: Visit the displays at Hokodate Visitor Center. It is a place to learn about the geopark.

検証：python3 scripts/check_experience_tags.py → OK。
指定pytestコマンド → 12 passed（0.23s、初回）。
公表例：nominal 0.743、ordinal 0.815、interval 0.849（小数3桁）。
α出典：[Krippendorff (2011), §§C–E](https://www.asc.upenn.edu/sites/default/files/2021-03/Computing%20Krippendorff%27s%20Alpha-Reliability.pdf)。
規則CLIとレビュー生成CLIを実行済み。未記入表でαはnull・比較件数0。

確認点：季節タグの規則によりunique=1が多い（60件）。中心=2の13件と併せ、固有性の強度を優先レビュー。
ナラティブ所属と12編のノード対応が弱い項目（例：ACT-0211、ACT-0903、ACT-0809）は所属を変更せず、活動の句だけを使用。
ACT-1004/1005のmove下方修正、乗馬のlocal規則値、短い根拠だけのlearn=1も確認対象。
単発企画・停止施設（ACT-0151、ACT-1104、ACT-1013等）は下書きの説明にも終了・中止・閉鎖を反映。
linesにplausibleな因果は採用していない。数値・期間・固有名詞を増やす際はline_sourcesと確度を再確認。
チェッカーは逐語引用と数値・形式を検査する。意味、固有名詞の英訳、語句の妥当性は人が確認する。
コミットせず、指定範囲の新規ファイルだけを残した。
