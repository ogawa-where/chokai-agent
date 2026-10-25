# 体験価値タグのコーディング手引き

対象は76活動×6次元＝456判断。現在のJSONは規則とLLMによる下書きで、人の確認は未実施です。定義の正本は [設計書 §1・§3](../superpowers/specs/2026-10-25-experience-based-design.md)、形式は [計画32「データの形」](../superpowers/plans/2026-10-26-32-experience-values.md) です。

| 次元 | 定義 |
| --- | --- |
| view：景色を眺め、五感で味わう | 眺め・音・水の冷たさなど、感覚がその体験の中心 |
| learn：知る・なるほどと思う | 成り立ち（火山・湧水・信仰）を知ることが中心。解説や展示がある |
| move：体を動かす・やりきる | 歩く・登る・漕ぐことそのものが中心で、達成感がある |
| rest：のんびり、ひと息つく | 静かで急がない。疲れを取る（温泉・湧水のほとり・休憩） |
| local：土地の暮らし・信仰にふれる | 地元の人・食・祭り・祈りの場に接する |
| unique：ここでしかできないこと | 鳥海山・この季節でしか見られない・できない |

強さは **0＝無い／根拠がない、1＝ある、2＝中心**。活動ごとに2は最大2つです。判断に迷ったら2ではなく1、引用が見つからなければ0にします。moveは「したい身体活動」であり、安全条件としての体力上限ではありません。uniqueは訪問者個人の新鮮さではなく、場所・季節の固有性です。満足・意味・感動など訪問者の結果を推定して付けません。

1. 活動を1件ずつ、活動レコードの名前・summary・subcategory・notes・season_tags・narrative_ids、08編の該当箇所、所属ナラティブの12編 §6ノードと照合します。
2. コーダー1（研究者）は `experience_tags_review.csv` の `coder1_value` に0/1/2、`coder1_note` に根拠の短い逐語引用と所在（例：summary、12編6.2ノード2）を記入します。下書きを採用する場合も自分の値を入力します。0は空欄と異なります。
3. **コーダー2には `experience_tags_coder2.csv` と原資料だけを渡します。下書きJSON、コーダー1の表、この作業の結果報告を見ず、独立に判断してください。** `coder2_value` と `coder2_note` を同様に記入します。両者とも全6次元を付けてから、その活動の2の数を確認します。
4. ファイルをUTF-8 CSVで保存し、IDとdimensionは変えません。空欄は未判断として残せます。両シートにはBOMが付いています。生成スクリプトは既存の表を保護し、再生成には別の出力先または明示的な `--overwrite` が必要です。

リポジトリのルートから実行します。

```bash
python3 scripts/experience_tags_alpha.py docs/research/experience_tags_review.csv docs/research/experience_tags_coder2.csv
python3 scripts/experience_tags_alpha.py --level nominal docs/research/experience_tags_review.csv docs/research/experience_tags_coder2.csv
python3 scripts/experience_tags_alpha.py --level interval docs/research/experience_tags_review.csv docs/research/experience_tags_coder2.csv
```

既定は順序尺度（ordinal）のKrippendorff αです。各次元と全体の参考値、人同士とLLM対各コーダーのα・単純一致率・比較件数を出します。空欄は欠測、比較ができないときはnullです。**目標α≥0.80、最低0.67**。全体のプール値で次元ごとの低い一致を隠さず、最低値を下回る次元は定義・例を見直して再コーディングします。修正前の表も版を付けて保存します。

独立評定を保存してαを計算した後、不一致を話し合い、コーダー1の表の `final_value` と `decision_note` に合意値・理由・原資料の所在・決定者を記録します。元のcoder列は上書きしません。合意に合わせてJSONのvaluesを手動更新し、whyには検証可能な短い逐語引用を残します。議論の説明を引用に混ぜず、決め方はdecision_noteで保持し、whyの引用と対応させて記録します。実際に確認した人だけをreviewed_byへ記入します。現時点で人の確認や一致度を主張しません。

linesの日本語・英語も確認します。数・固有名詞はline_sourcesで追跡し、料金・予約条件を入れません。plausibleの説明を採用する場合は「〜とされています」／“is said to ...”に留めます。ナラティブ所属は必ずしも12編の特定ノードとの対応を保証しません。nodeの直接対応がない活動の句は、活動レコードの内容だけで接続します。

```bash
python3 scripts/check_experience_tags.py
python3 scripts/make_experience_review_sheets.py --out-dir /tmp/experience-review-new
```

研究者が優先して確認する箇所は結果報告の「確認点」を参照してください。
