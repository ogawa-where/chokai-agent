# フロンティアラボ（Anthropic / OpenAI）の検索・RAG・エージェント検索の設計指針 — 2026年10月時点のサーベイ

- 作成: 2026-10-08
- 目的: 「ハイブリッド検索やBM25的な語彙検索は古い技術ではないか」という問いに対し、**設計を見直すべきか判断する材料**を公式一次情報から集める
- 対象: Anthropic 公式（engineering 全25本の目録・docs・Cookbook・Claude Code ドキュメント）、OpenAI 公式（developers.openai.com の API docs / reference / blog、cookbook.openai.com、openai-cookbook リポジトリ）、および補足としてベンダー公式ドキュメントと2025〜2026年の論文
- 関連: `02R_retrieval_results.md`（現行検索の実測）／`03_tools_and_eval.md`（ツール仕様）／`08_eval_report.md`／`09_gazetteer_survey.md`（語彙オンリー方向の検討）
- 出典規律: WebSearch で探し、**WebFetch で実ページを開いて確認した記述のみを書いた。** スニペットのみの情報は `[スニペットのみ・未確認]` と明記し、断定には使っていない。確認できなかったものは「見つからなかった」と書いた。推測で補っていない。
- 日付の扱い: 各記述に判明した公開日・最終更新日を付した。**`developers.openai.com` の guide/reference 群はページ内に公開日表記を持たない**（HTTP `last-modified` はサイトビルド時刻）ため「ページ上では日付特定不可」と記載した。OpenAI Cookbook の日付は同リポジトリの `registry.yaml` の `date:` フィールドに由来する。

---

## 1. 結論

**語彙チャネルは古くない。2026年10月時点で、Anthropic と OpenAI はいずれも「密ベクトル＋語彙（疎）を Reciprocal Rank Fusion で融合し、その上に再ランクを載せる」構成を、自社のマネージド検索製品の実装として出荷している。** 最も直接的な証拠は2つで、(a) Anthropic の Tool Search Tool はサーバ側の既定実装として **regex と BM25** の2種のみを提供し、埋め込みはクライアント側 custom 実装に回している（2025-11、2026-10時点で現役）。(b) OpenAI のマネージド `file_search` は **`ranking_options.hybrid_search` で `embedding_weight` / `text_weight` を調整でき**、API リファレンスはそれを「semantic embedding matches versus **sparse keyword matches**」の RRF バランスと明記している。再ランクも健在で、OpenAI は `ranker: "none"` で**明示的に切る**設計（＝既定でオン）、Anthropic は推奨ベンダー Voyage の `rerank-3`（2026-09-30）に「Recommended for most applications」と書いている。

**ただし「2026年に語彙併用を推奨した*新規の記事*」は、両社ともに見つからなかった。** Anthropic の明文の推奨は2024-09-19 の Contextual Retrieval が最後で、engineering 記事25本の完全目録を確認した結果、以降に retrieval を主題にした記事は1本もない（撤回も更新もされていない）。OpenAI 側は、API ドキュメント全文（`llms-full.txt` 5.35MB）に **"BM25" という文字列が1度も出現せず**、ハイブリッドに言及するのは1文のみで、自前構築パイプラインに語彙索引を足せという推奨はどこにもない。つまり両社の2026年の立場は「**ハイブリッドは自社マネージド実装の内部仕様であって、顧客への設計推奨ではない**」である。両社の投資方向は検索スコアリングではなく、エージェント的な多段検索（Deep Research、`search`+`fetch`、`max_tool_calls`）とコンテキスト経済（compaction、tool search、progressive disclosure）に移っている。

**2026年の本当の対立軸は「密 vs 語彙」ではなく「大域的なランク付き検索 vs エージェント的な反復探索」である。** そしてランク付き検索の陣営内では語彙併用はほぼ全会一致で、本調査で開いたベンダー公式ドキュメントのうちハイブリッドを撤回したものはゼロだった。注目すべきは、「埋め込みは要らない」側の最強の2026年論文（Amazon, AAAI 2026）が攻撃しているのは**ベクトルDB**であって語彙チャネルではなく、その代替として提案しているのが **grep** だという点である。**「密のみで足り、語彙は落としてよい」と論じる信頼できる2025〜2026年の情報源は、本調査では1つも見つからなかった。**

**本プロジェクトの現構成（密 ruri-v3-310m ＋ 学習済みスパース bge-m3 lexical ＋ RRF ＋ cross-encoder 再ランク ＋ 2ツールの agentic ループ）は、2026年の指針に照らして妥当であり、検索アーキテクチャの変更は不要である。** 固有名詞・地名中心の閉じたコーパスという条件は、2026年のベンダー文書2つ（Google 2026-10-07、Azure 2026-08-31）が名指しで「密検索が失敗する領域」として挙げているものに正確に合致する。加えて ICLR 2026 採択の理論論文（LIMIT）は、**コーパスが小さいことは単一ベクトル密検索を救わない（むしろ悪化する）**ことを実測で示しており、「14編・104万字だから密で十分だろう」という直感は逆であると判明した。

**変えるべき点は1つだけ、それも検索方式ではなく再ランクモデルである。** 現行の `BAAI/bge-reranker-v2-m3` は、日本語リランカーの独立した2つの評価（モデル作者 cl-nagoya と第三者 hotchpotch）でいずれも下位にあり、`cl-nagoya/ruri-v3-reranker-310m` が **JQaRA nDCG@10 で 67.3 → 86.9（+19.6ポイント）**、しかも**パラメータは 568M → 315M と小さく**、現行の密モデルと同じ ModernBERT-Ja 系、8192トークン、Apache-2.0、`CrossEncoder()` で差し替え可能である。これが本調査で見つかった唯一の「明確に変えるべき点」である。

---

## 2. 調査結果

A〜D の4区分で報告する。A（Anthropic 公式）と B（OpenAI 公式）が一次情報の本体、C が本調査の核心である「語彙検索の扱い」の集約、D が公式以外で一次性の高いもの（ベンダー公式ドキュメントと2025〜2026年の論文）である。

## A. Anthropic 公式（確認済み一次情報）

### A-1. Introducing Contextual Retrieval
- URL: https://www.anthropic.com/engineering/contextual-retrieval
- 公開日: **2024-09-19**（engineering インデックス上の日付と本文一致）
- ノートブック版: https://platform.claude.com/cookbook/capabilities-contextual-embeddings-guide （**2024-09-13**）

要点（本文から）:
- ハイブリッド推奨の明文: 「RAG solutions can more accurately retrieve the most applicable chunks by combining the embeddings and BM25 techniques.」理由として、埋め込みは意味関係に強い一方 BM25 は完全一致に強く、「Error code TS-999」のような文字列を埋め込みは取りこぼすと述べる。
- 数値（**top-20 chunk の retrieval failure rate**、コードベース／小説／ArXiv／科学論文の複数ドメイン）:
  - Contextual Embeddings 単独: 5.7% → 3.7%（**−35%**）
  - Contextual Embeddings + Contextual BM25: 5.7% → 2.9%（**−49%**）
  - 上記 + 再ランク: 5.7% → 1.9%（**−67%**）
- Cookbook の実測表（**9コードベース・248クエリ・各クエリに golden chunk 1つ**、指標 Pass@k）:

| 構成 | Pass@5 | Pass@10 | Pass@20 |
|---|---|---|---|
| Baseline RAG | 80.92% | 87.15% | 90.06% |
| + Contextual Embeddings | 88.12% | 92.34% | 94.29% |
| + Hybrid Search (BM25) | 88.86% | 92.31% | 95.23% |
| + Reranking | 92.15% | 95.26% | 97.45% |

  → **重要な注意**: この表では「Contextual Embeddings の上に BM25 を足した分」は Pass@5 で +0.74pt、Pass@10 では **−0.03pt（わずかに悪化）**、Pass@20 で +0.94pt にすぎない。ブログの「−49%」は *baseline 比の合算効果* であり、BM25 の限界寄与はこのデータセットでは小さい。語彙チャネルの寄与量はコーパス依存であることを、Anthropic 自身のデータが示している。
- 融合方式（Cookbook コード、verbatim）: Elasticsearch BM25 と密検索をそれぞれ **150件** 取り、`semantic_weight=0.8 / bm25_weight=0.2` の重み付き `1/(rank+1)` で合算。「These weights are tunable—experiment to optimize for your use case」。
- 再ランク: 上位 **150候補 → 20件** に絞る構成。「reranking adds an extra step at runtime, it inevitably adds a small amount of latency」。
- RAG不要の閾値: 「If your knowledge base is smaller than 200,000 tokens (about 500 pages of material), you can just include the entire knowledge base in the prompt」。
- チャンク: 「The choice of chunk size, chunk boundary, and chunk overlap can affect retrieval performance」。具体値の推奨は本文になし。
- **更新・撤回・続報の有無**: 記事本文に訂正・追記は見当たらない。anthropic.com/engineering のインデックス（2026-10-08 時点で Apr 2026 までの記事を掲載）に、この記事を更新・置換する retrieval 専用の後継記事は**存在しない**。Cookbook 側も Sep 2024 付のまま現役レシピとして掲載されている（撤回されていない）。

含意: 本プロジェクトの「密＋疎＋再ランク」は、Anthropic が明示的に推奨した構成そのもの。ただし語彙チャネルの寄与量は自前実測に依存すべき（本プロジェクトは +7.5pt を実測しており、Anthropic のコードベース実験より寄与が大きい）。

### A-2. Effective context engineering for AI agents
- URL: https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents
- 公開日: **2025-09-29**

要点（verbatim 引用）:
- 現状認識: 「many AI-native applications employ some form of embedding-based pre-inference time retrieval」— 埋め込み事前検索が主流である、という記述。否定ではない。
- 方向性: チームはそれを 「augmenting these retrieval systems with 'just in time' context strategies」 している。**置換ではなく補強**という語を使っている。
- Claude Code の例: 「primitives like glob and grep allow it to navigate its environment and retrieve files just-in-time」。
- **ハイブリッド戦略の明文**: 「hybrid strategy, retrieving some data up front for speed, and pursuing further autonomous exploration」。CLAUDE.md は前倒しで投入し、glob/grep は実行時に使う、という併用。
- 実行時探索のコスト: 「runtime exploration is slower than retrieving pre-computed data」— agentic search の欠点を公式に認めている。
- インデックス鮮度: 「effectively bypassing the issues of stale indexing and complex syntax trees」。
- ファイルシステムの構造が信号になる: 「Folder hierarchies, naming conventions, and timestamps all provide important signals」「timestamps can be a proxy for relevance」。
- 情報過多の害: 「drowning in exhaustive but potentially irrelevant information」。
- ツール設計: 「Tools should be self-contained, robust to error, and extremely clear with respect to their intended use.」失敗例は 「bloated tool sets that cover too much functionality or lead to ambiguous decision points」。処方は 「curating a minimal viable set of tools」。
- 長期化対策: compaction（履歴要約）／structured note-taking（NOTES.md 等の外部メモリ）／sub-agent（1,000–2,000トークンの要約を親に返す）。

含意: **「埋め込み検索は古い」とは書いていない。** 書いてあるのは「事前検索＋実行時探索の併用（hybrid strategy）」で、かつ実行時探索は遅いと明記。本プロジェクトの「事前インデックス（密＋疎）＋ LLM が必要なだけ呼ぶ tool-calling ループ」は、この記事の hybrid strategy の定義に正確に合致する。ツール数2は 「minimal viable set of tools」 と整合。

### A-3. Writing effective tools for agents — with agents
- URL: https://www.anthropic.com/engineering/writing-tools-for-agents
- 公開日: **2025-09-11**

要点:
- 「More tools don't always lead to better outcomes.」ワークフロー単位の統合を推奨（`list_users`+`list_events`+`create_event` → `schedule_event`）。
- **検索ツールを list ツールより優先**: `list_contacts` ではなく `search_contacts`。理由は 「if an LLM agent uses a tool that returns ALL contacts…it's wasting its limited context space」。また `read_logs` ではなく `search_logs`（関連行＋前後文脈のみ返す）。
- トークン効率: 「pagination, range selection, filtering, and/or truncation with sensible default parameter values」。Claude Code では 「tool responses [are] restrict[ed] to 25,000 tokens by default」。`ResponseFormat` enum で concise(72トークン)/detailed(206トークン)を選ばせる例。
- **検索の呼び方の指針**: 「many small and targeted searches instead of a single, broad search」。
- 評価駆動: 現実的な eval タスクを作り（「overly simplistic sandbox environments」を避ける）、accuracy・runtime・token consumption・tool errors を計測。良い eval タスクは 「might require multiple tool calls—potentially dozens」。
- 命名: namespacing（`asana_search` / `jira_search`）に 「non-trivial effects on tool-use evaluations」。
- 戻り値: 「Tool implementations should take care to return only high signal information.」UUID より自然言語の名前を返すと 「significantly improves Claude's precision…by reducing hallucinations」。
- 「Even small refinements to tool descriptions can yield dramatic improvements」。

含意: 2ツール構成（search_knowledge / grep_knowledge）はこの指針に適合。改善の着眼点は (a) 戻り値のトークン上限と truncation の既定値、(b) 「小さく複数回検索せよ」をツール description/システムプロンプトに書いているか、(c) 戻り値に UUID/チャンクIDではなく見出しパンくずを載せる（既に実施済み）。

### A-4. Introducing advanced tool use on the Claude Developer Platform
- URL: https://www.anthropic.com/engineering/advanced-tool-use
- 公開日: **2025-11-24**
- 対応ドキュメント: https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool

**本調査で最も直接的な一次証拠。** Anthropic が2025年11月に出し、2026年10月時点で現役の「Tool Search Tool」は、サーバ側の既定実装として **regex と BM25 の2種のみ**を提供している。

- 記事本文（verbatim）: 「The Claude Developer Platform provides regex-based and BM25-based search tools out of the box, but you can also implement custom search tools using embeddings or other strategies.」
- ドキュメント上の型名: `tool_search_tool_regex_20251119`（Claude が Python `re.search()` パターンを書く。最大200文字）と `tool_search_tool_bm25_20251119`（自然言語クエリ。最大500文字）。両者とも tool name / description / 引数名 / 引数説明を検索対象にする。
- 埋め込みは **custom（クライアント側）実装** の位置づけ: 「This lets you use search methods the built-in variants don't provide, such as embedding-based retrieval」。別途 Cookbook レシピ「Tool search with embeddings」（2025-11）がある。
- 効果の数値（条件つき）: 定義のコンテキストが ~55k→85%以上削減（GitHub/Slack/Sentry/Grafana/Splunk の多サーバ構成）。記事では 77K→8.7K トークン（85%減）。MCP 評価でのツール選択精度は Opus 4 で 49%→74%、Opus 4.5 で 79.5%→88.1%。
- 適用判断: ツール10個以上、定義が10kトークン超、MCPサーバ複数集約（200+ツール）なら使う。10個未満・毎回使う・定義が小さい（合計100トークン未満）なら不要。
- 「Claude's ability to pick the right tool degrades once you exceed 30–50 available tools.」

含意: **2026年時点の Anthropic は、自社プロダクトの既定検索エンジンとして BM25 を出荷している。** 「BM25 は古い」という主張と、フロンティアラボの実際の出荷物は逆向き。なお本プロジェクトのツール数は2なので、Tool Search Tool 自体は不要（公式の非推奨条件「10個未満」に該当）。

### A-5. Claude Code の検索アーキテクチャ（公式ドキュメント）
- URL: https://code.claude.com/docs/en/tools-reference / https://code.claude.com/docs/en/how-claude-code-works / https://code.claude.com/docs/en/best-practices
- 参照日: 2026-10-08（これらは継続更新ドキュメントで、公開日表記はない）

公式記述から判明すること:
- 組み込みツールのカテゴリ表は5分類で、検索は 「**Search** | Find files by pattern, search content with regex, explore codebases」。**regex と明記されており、semantic / vector / embedding 検索のツールは一覧に存在しない。**
- 「Code intelligence」カテゴリは別立てで、「See type errors and warnings after edits, jump to definitions, find references (requires code intelligence plugins)」。つまり意味的な補助は **LSP（記号解決）** であって埋め込みではない。
- Grep の実体（verbatim）: 「Grep is built on [ripgrep](https://github.com/BurntSushi/ripgrep) and uses ripgrep's regex syntax, not POSIX grep.」`glob`/`type` によるスコープ絞り、`multiline`、`.gitignore` 尊重、`content` 出力に file+line number。
- さらに踏み込んだ事実: 「On macOS, Linux, and WSL, Claude Code leaves Glob and [Grep](#grep-tool-behavior) out of the default tool set, and Claude searches with `find` and `grep` through the Bash tool instead. In Claude's shell those two commands run embedded versions of `bfs` and `ugrep`」。**既定ではツールすら使わず、シェルの grep 相当（ugrep）で検索している。**
- best-practices / how-claude-code-works の全文に、コードベースの埋め込みインデックスや vector DB への言及は**ない**。context 管理の処方は `/clear`・compaction・subagent・skills の遅延ロードであって、インデックス構築ではない。

**「vector search について公式が何と言っているか」への回答**: Claude Code の公式ドキュメントは、vector search / embedding search に**肯定も否定もしていない。言及自体が存在しない。** 存在するのは「regex（ripgrep/ugrep）＋ LSP ＋ Read」という構成の記述のみ。したがって「Anthropic が公式に vector search を否定した」と書いている二次記事（Milvus blog, vadim.blog, mindstudio.ai 等を検索で確認）は、公式文書に根拠を持たない。**公式一次情報の範囲では「明示的な否定の記述は見つからなかった」が正確な記述である。**

含意: コード検索（識別子の完全一致が支配的・インデックスが即座に陳腐化する）と、本プロジェクトの観光知識検索（自然言語の言い換えが支配的・コーパスは静的な14編Markdown）は、タスク構造が異なる。Claude Code が grep だけで足りるのは、前者の性質（クエリが識別子そのもの）に依存している。本プロジェクトの eval では、エイリアス展開＋grep 系の語彙のみのアプローチが密＋疎に対して効果ゼロだったことが既に実測されている（`02R` §4、`09_gazetteer_survey.md`）。

### A-6. How we built our multi-agent research system
- URL: https://www.anthropic.com/engineering/multi-agent-research-system
- 公開日: **2025-06-13**

要点:
- アーキテクチャの性格（verbatim）: 「our architecture uses a multi-step search that dynamically finds relevant information, adapts to new findings, and analyzes results to formulate high-quality answers」。これを 「static retrieval」 と対比している。
- クエリ幅の指針: 「Agents often default to overly long, specific queries that return few results.」処方は 「start with short, broad queries, evaluate what's available, then progressively narrow focus」。
- 労力のスケーリング規則: 「Simple fact-finding requires just 1 agent with 3-10 tool calls, direct comparisons might need 2-4 subagents with 10-15 calls each, and complex research might use more than 10 subagents with clearly divided responsibilities.」
- 評価: LLM-as-judge で factual accuracy / citation accuracy / completeness / source quality / tool efficiency のルーブリック採点。「We started with a set of about 20 queries representing real usage patterns.」
- 数値: Opus 4 lead + Sonnet 4 subagents が単体 Opus 4 を内部 research eval で **+90.2%**。
- **埋め込みインデックスを選ばなかった理由の明示的な記述は見つからなかった。** 対象が web 検索（外部・動的・巨大）であることが前提で、閉じたコーパスとの比較は論じていない。

含意: 「1問あたり何回検索させるか」の公式の目安が得られる。本プロジェクトの観光Q&A は大半が 「Simple fact-finding」= **3〜10 tool calls** の帯。クエリは「短く広く始めて絞る」をシステムプロンプトに入れる価値がある。

### A-7. Code execution with MCP: Building more efficient agents
- URL: https://www.anthropic.com/engineering/code-execution-with-mcp
- 公開日: **2025-11-04**

要点:
- 「reduces the token usage from 150,000 tokens to 2,000 tokens—a time and cost saving of 98.7%」（全ツール定義を前倒し投入する場合との比較）。
- ツール発見はファイルツリーの探索で行う: 「a file tree of all available tools from connected MCP servers」を 「read tool definitions on-demand, rather than reading them all up-front」。あるいは 「a `search_tools` tool can be added to the server to find relevant definitions」。
- 大きな結果集合はコード内で処理: 「filter and transform results in code before returning them」。10,000行のスプレッドシートで 「The agent sees five rows instead of 10,000」。

含意: 検索結果が大きいとき、文脈に全文を流さずコードで絞る発想。本プロジェクトは2ツールなので前段は不要だが、「検索ツールの戻り値をどこで絞るか」の設計思想は流用できる。

### A-8. Equipping agents for the real world with Agent Skills
- URL: https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills
- 公開日: **2025-10-16**

要点（progressive disclosure の3段）:
1. 「At startup, the agent pre-loads the `name` and `description` of every installed skill into its system prompt.」
2. 「If Claude thinks the skill is relevant to the current task, it will load the skill by reading its full `SKILL.md` into context.」
3. 「These additional linked files are the third level (and beyond) of detail, which Claude can choose to navigate and discover only as needed.」
- 「the amount of context that can be bundled into a skill is effectively unbounded」（ファイルシステムとコード実行がある前提）。
- 分割指針: 「When the `SKILL.md` file becomes unwieldy, split its content into separate files and reference them. If certain contexts are mutually exclusive or rarely used together, keeping the paths separate will reduce the token usage.」

含意: 本プロジェクトの「14編 Markdown ＋ 見出しパンくず」は、この progressive disclosure の構造にそのまま対応する。14編の目次（タイトル＋1行説明）をシステムプロンプトに常駐させ、検索結果からの編ルーティングを効かせる設計は公式指針に沿う。

### A-9. Demystifying evals for AI agents
- URL: https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents
- 公開日: **2026-01-09**（本調査で確認した Anthropic の最新の評価方法論記事）

要点:
- 規模: 「20-50 simple tasks drawn from real failures is a great start.」理由は 「each change to the system often has a clear, noticeable impact, and this large effect size means small sample sizes suffice」。成熟後は 「More mature agents may need larger, more difficult evals to detect smaller effects.」
- グレーダの併用: 「Combine grader types. Groundedness checks verify that claims are supported by retrieved sources, coverage checks define key facts a good answer must include, and source quality checks confirm the consulted sources are authoritative, rather than simply the first retrieved」。
- 結果と過程を分けて見る: outcome（環境の最終状態）と transcript（`n_turns`, `n_toolcalls`, `n_total_tokens`）。
- 非決定性: pass@k（k回中1回成功する確率）と pass^k（k回全部成功する確率。本番向けにより厳しい）。
- LLM-judge: 「LLM-as-judge graders should be closely calibrated with human experts」「give the LLM a way out, like providing an instruction to return 'Unknown' when it doesn't have enough information」「grade each dimension with an isolated LLM-as-judge rather than using one to grade all dimensions」。

含意: 本プロジェクトの eval セット44問は公式の推奨レンジ（20〜50）内。欠けているのは (a) **pass^k による安定性測定**（tool-calling ループは非決定的）、(b) **groundedness / coverage / source quality の3分離グレーダ**、(c) transcript 指標（tool call 回数・総トークン）の継続計測。

### A-10. Claude 製品側の retrieval（参考）
- 「RAG for projects」 https://support.claude.com/en/articles/11473015 （最終更新「over a month ago」）: Projects の内容が文脈窓を超えると自動で RAG に切り替わり、Claude は 「a project knowledge search tool」 で検索する。**検索方式（密／語彙／ハイブリッド）・チャンク戦略の記述は見つからなかった。** 「When possible, projects will use in-context processing for optimal performance」とあり、長文脈が使えるならそちらを優先する設計。
- Claude Research（https://claude.com/blog/research、**2025-04-15**）: 「Claude operates agentively, conducting multiple searches that build on each other while determining exactly what to investigate next.」
- Anthropic Academy「A Multi-index RAG pipeline」（https://academy.claude.com/courses/claude-with-google-cloud-s-vertex-ai/a-multi-index-rag-pipeline、**公開日表記なし**）: **密ベクトル（cosine）＋ BM25 を Reciprocal Rank Fusion で融合**する構成を教えている。「Combines semantic understanding with exact keyword matching」、この構成は 「delivers significantly more robust retrieval than either method alone」。RRF を使う理由は、cosine 類似度と BM25 スコアは尺度が違って直接合算できないため、と説明。
- Cookbook「MongoDB Atlas with Claude Managed Agents」（https://platform.claude.com/cookbook/managed-agents-cma-with-mongodb-atlas、**2026-06-22**）: **本調査で見つかった Anthropic 公式の最も新しい retrieval レシピ。** 4パターン（`$vectorSearch` / `$search`(BM25) / `$rankFusion`(RRF) / `$graphLookup`）を教え、全文検索の役割を verbatim でこう説明している: 「Keyword and phrase matching over text fields — **this is what catches the exact names, IDs, and codes that embeddings blur.**」ハイブリッドは 「Fuse the vector and full-text rankings into one result set. `$rankFusion` (MongoDB 8.0+) runs both input pipelines server-side and combines them by reciprocal rank」。既定は両枝 weight 1 の均等、`"combination": {"weights": {...}}` で傾斜可能。枝ごとの候補数 `per_branch = max(k*4, 20)`、vector の `numCandidates = max(50, k*10)`。エージェントに出すツールは6個（うちデータ系5個）で、ハイブリッド検索は `hybrid_search_similar_frauds` という1ツールに畳まれている。
- 「Search results」API（https://platform.claude.com/docs/en/build-with-claude/search-results）: 自前検索の結果を `search_result` ブロックで返すと引用が付く機能。「Use them in RAG (Retrieval-Augmented Generation) applications where Claude needs to attribute answers to your documents.」**検索方式については完全に不干渉**で、密／語彙どちらを使うべきかの記述はない。ベストプラクティスは 「Return only the most relevant results to avoid context overflow」「Break long content into logical text blocks to give Claude finer citation boundaries」。

含意: **2026年6月付の Anthropic 公式レシピが、密＋BM25 の RRF 融合を現役の推奨パターンとして教えており、語彙チャネルの役割を「埋め込みがぼかす固有名・ID・コードを捕まえる」と明言している。** これは本プロジェクトの構成と語彙チャネルの採用理由に対する、2026年時点の直接的な追認である。

### A-11. 追加で確認した Anthropic 一次情報

**engineering 記事の完全目録（2026-10-08 時点、計25本）を取得して確認した結果:**
retrieval / search を主題にした記事は **Contextual Retrieval（2024-09-19）1本のみ**。2025〜2026年に公開された25本中の新しいもの（Harness design for long-running application development 2026-03-24、Scaling Managed Agents 2026-04-08、Demystifying evals 2026-01-09 ほか）には、検索方式の推奨変更に当たる記述はない。すなわち **Anthropic は Contextual Retrieval を更新も撤回もしていないが、2年間アップデートもしていない。**
- 参考: Harness design for long-running application development（2026-03-24）は検索・インデックスに関する記述を持たない。retrieval 隣接の言及は compaction/context reset のみ（「While compaction preserves continuity, it doesn't give the agent a clean slate, which means context anxiety can still persist.」）。数値は solo run 20分/$9 対 full harness 6時間/$200（同一タスク、レトロゲーム作成）。

**Code intelligence plugins（https://code.claude.com/docs/en/plugins/code-intelligence、参照日 2026-10-08）**
grep の限界に対する Anthropic の公式な処方が LSP であることの直接証拠。verbatim:
- 「finds definitions and references by symbol instead of by text search」
- 「Claude gets an `LSP` tool that looks up symbols through the server instead of searching text for them.」
対応言語は13（clangd/csharp-ls/gopls/jdtls/kotlin-lsp/liquid/lua/intelephense/pyright/ruby-lsp/rust-analyzer/sourcekit/typescript）。**埋め込みによる意味検索プラグインは公式マーケットプレイスに存在しない。**

**Embeddings ドキュメント（https://platform.claude.com/docs/en/build-with-claude/embeddings、参照日 2026-10-08）**
- 「Anthropic does not offer its own embedding model. One embeddings provider with a wide variety of models and capabilities is Voyage AI by MongoDB.」
- 推奨モデル（2026年現行世代）: `voyage-4-large`（最高品質）/ `voyage-4` / `voyage-4-lite` / `voyage-code-4` / `voyage-4-nano`（**Apache-2.0 のオープンウェイト**、HuggingFace から自前実行、32,000トークン、2048次元既定）。いずれも Voyage 4 blog post 2026-01-15。
- **`voyage-context-4`**（Voyage blog 2026-06-29、context length 120,000）: 「Contextualized chunk embeddings optimized for general-purpose and multilingual retrieval quality」。`contextualized_embed()` で呼ぶ。説明文は 「produce chunk-level vectors that capture full document context **without manual metadata augmentation**」。
- 再ランカー: `rerank-3`（Voyage blog 2026-09-30）に 「**Highest accuracy. Recommended for most applications.**」 と明記。
- 量子化: `int8`/`uint8` で4倍、`binary`/`ubinary` で32倍の削減。Matryoshka による次元切り詰め（256次元など）をサポート。
- **このページにハイブリッド検索・BM25・語彙検索への言及は一切ない。** 密ベクトルのみの説明で終わっている（「The embeddings allow you to do semantic search / retrieval in the vector space.」）。これは「Anthropic が語彙併用を否定している」証拠ではなく、**このページの主題が埋め込み単体だから**である。同じ会社の Cookbook とアカデミーは BM25 併用を教えている。

**Tool search with embeddings レシピ（https://platform.claude.com/cookbook/tool-use-tool-search-with-embeddings、2025-11-24）**
`all-MiniLM-L6-v2`（384次元、ローカル実行）を使う埋め込み版ツール検索。Next Steps に verbatim で 「Experiment with different embedding models (e.g., larger models like `all-mpnet-base-v2`) or **implement hybrid search combining semantic and keyword matching (BM25)**」。つまり **埋め込み版のレシピ自身が、品質改善の次手として BM25 併用を挙げている。**

**Knowledge graph construction with Claude（https://platform.claude.com/cookbook/capabilities-knowledge-graph-guide、2026-03-23）**
- 動機（verbatim）: 「You have a pile of unstructured documents and need to answer questions that span them… No single document contains the answer. **RAG retrieval won't chain the facts for you. You need a knowledge graph**: entities as nodes, typed relations as edges, so that multi-hop reasoning becomes graph traversal.」
- 構成: 抽出は Haiku 4.5（schema 制約つき構造化出力、Pydantic）、エンティティ解決と要約は Sonnet 4.6。NetworkX MultiDiGraph に組み、2ホップ部分グラフをトリプル列に直列化して Claude に渡す。**ベクトル／キーワード検索との併用はしていない（純粋にグラフ巡回）。**
- デモの規模: 36 raw entities → 22 canonical。
- 評価（gold triple セット比）: Apollo 11 文書で F1 0.71・**Precision 1.00 / Recall 0.55**、Neil Armstrong 文書で F1 0.55・**Precision 1.00 / Recall 0.38**。解決後も Apollo program・Saturn V・Kennedy Space Center を取りこぼす。
- 含意: **高精度・低再現**。「複数文書にまたがる多ホップ質問」が主要な失敗モードでない限り、本プロジェクトでの費用対効果は低い。

---

## B. OpenAI 公式（確認済み一次情報）

**調査方法に関する注記**: `platform.openai.com/docs/*` は現在 `developers.openai.com/api/docs/*` へ301リダイレクトする。同サイトは全ページの Markdown 版を `.md` 付与で公開し、`llms.txt` 索引と結合版 `llms-full.txt` も提供している。本節は**その raw Markdown と、`openai/openai-cookbook` リポジトリの実体**を直接取得して確認した。なお **`openai.com/index/*` と `help.openai.com/*` はこの環境から HTTP 403 を返し開けなかった**（curl でも UA を変えても不可）。該当する記事は §B-11 に列挙する。

**日付に関する全体的な留保**: `developers.openai.com` の guide / reference 群は**ページ内に公開日・最終更新日の表記を持たない**。HTTP `last-modified` は全ページ共通でサイトのビルド時刻（2026-10-08）を返すため、内容の日付ではない。以下「ページ上では日付特定不可」と記す。Cookbook の日付は OpenAI 自身の `registry.yaml` の `date:` に由来し信頼できる。

### B-1. Retrieval ガイド（概念上の正典ページ）
- URL: https://developers.openai.com/api/docs/guides/retrieval （raw: `.../retrieval.md`）
- 日付: ページ上では特定不可。索引の説明文は 「Learn how to search your data using semantic similarity with the OpenAI API.」

**枠づけは「意味検索が第一」で、古典的キーワード検索はそれが凌駕する対象として描かれている。**
- 「The **Retrieval API** allows you to perform **semantic search** over your data, which is a technique that surfaces semantically similar results—even when they match few or no keywords.」
- 「Importantly, this includes results with few or no shared keywords, **which classical search techniques might miss**.」
- クエリ `"When did we go to the moon?"` の実例表で、最良の回答が **キーワード類似度0% / 意味類似度65%** になることを示し、「Notice how the most relevant result contains none of the words in the search query.」と結ぶ。条件も明記されている: 「(Keyword similarity uses intersection over union; semantic similarity uses cosine similarity with `text-embedding-3-small`.)」

**しかし同じページの `### Ranking` 節に、OpenAI の API ドキュメント全体でただ1つのハイブリッド検索の記述がある（verbatim）:**
> 「If you find that your file search results are not sufficiently relevant, you can adjust the `ranking_options` to improve the quality of responses. This includes specifying a `ranker`, such as `auto` or `default-2024-08-21`, and setting a `score_threshold` between 0.0 and 1.0. A higher `score_threshold` will limit the results to more relevant chunks, though it may exclude some potentially useful ones. **When `ranking_options.hybrid_search` is provided you can also tune `hybrid_search.embedding_weight` (`rrf_embedding_weight`) and `hybrid_search.text_weight` (`rrf_text_weight`) to control how reciprocal rank fusion balances semantic embedding matches vs. sparse keyword matches.** Increase the former to emphasize semantic similarity, increase the latter to emphasize textual overlap, and ensure at least one of the weights is greater than zero.」

**チャンク戦略の推奨値（verbatim、本プロジェクトの比較対象として重要）:**
- 「By default, `max_chunk_size_tokens` is set to **`800`** and `chunk_overlap_tokens` is set to **`400`**, meaning every file is indexed by being split up into 800-token chunks, with 400-token overlap between consecutive chunks.」
- 制約: 「`max_chunk_size_tokens` must be between 100 and 4096 inclusive.」／「`chunk_overlap_tokens` must be non-negative and should not exceed `max_chunk_size_tokens / 2`.」
- **既定値から外れるべき条件についての記述は見つからなかった。** チューニング指針は書かれていない。

**クエリ書き換え（query rewriting）:**
- 「Certain query styles yield better results, so we've provided a setting to automatically rewrite your queries for optimal performance. Enable this feature by setting `rewrite_query=true` when performing a `search`. The rewritten query will be available in the result's `search_query` field.」
- 実例は**機能語を落としてキーワード列に寄せる**方向: 「I'd like to know the height of the main office building.」→「primary office building height」、「What are the safety regulations for transporting hazardous materials?」→「safety regulations for hazardous materials」。

**属性フィルタ:**
- 「Attribute filtering helps narrow down results by applying criteria… You can define and combine criteria in `attribute_filter` to target files based on their attributes **before performing semantic search**.」比較フィルタと 「**compound filters** to combine multiple filters using `and` and `or`」。属性は 「at most 16 keys, with a limit of 256 characters each」。

**制限値・価格:**
- 「The maximum file size is 512 MB. Each file should contain no more than 5,000,000 tokens per file」／「A response will contain 10 results maximum by default, but you can set up to **50** using the `max_num_results` parameter.」／ファイル追加は vector store ID ごとに 300 req/min。
- ストレージ: 1GB まで無料、「Beyond 1 GB」は 「$0.10/GB/day」。課金は 「the size of parsed chunks and their corresponding embeddings」 に基づく。
- **vector store あたりの最大ファイル数・最大バイト数の記述は見つからなかった。**
- 小さいが重要な注意: ガイド内の Ruby サンプルに 「# Live validation of per-file batches returned default chunking despite overrides.」というコメントがあり、**バッチ呼び出しでのファイル単位チャンク上書きが黙って既定値に戻る場合がある**ことを OpenAI 自身が注記している。

**含意**: OpenAI のマネージド検索は、概念的な枠づけでは密優先だが、**ハイブリッド（埋め込み＋疎キーワードの RRF）は実在し、出荷され、調整可能である。** ただし記述は1文とAPIスキーマだけで、重みの選び方の指針はない。チャンク既定値 **800トークン／オーバーラップ400** は、本プロジェクトの「`###`単位→800字再分割」と偶然ながら同じオーダーである（ただしトークン対文字の違いがあり、日本語800字は概ね500〜800トークン）。

### B-2. File search ツールガイド（Responses API）
- URL: https://developers.openai.com/api/docs/guides/tools-file-search
- 日付: ページ上では特定不可（サンプルのモデルが `gpt-6-astra` なので現行）

- **ハイブリッドの明言はこの1文のみ**: 「It enables models to retrieve information in a knowledge base of previously uploaded files through **semantic and keyword search**.」
- 「This is a hosted tool managed by OpenAI… When the model decides to use it, it will automatically call the tool, retrieve information from your files, and return an output.」
- カスタマイズ節は3つだけ。結果数制限（「This can help reduce both token usage and latency, but may come at the cost of reduced answer quality」）、検索結果の同梱（`include=["file_search_call.results"]`、既定では返らない）、メタデータフィルタ（retrieval ガイドに丸投げ）。
- **このページに `ranking_options` / `ranker` / `score_threshold` / `hybrid_search` / チャンク数値 / 制限値の記述はない。** つまりこのページだけではマネージド file_search をチューニングできない。
- 対応ファイル形式は23種（`.c .cpp .cs .css .doc .docx .go .html .java .js .json .md .pdf .php .pptx .py .rb .sh .tex .ts .txt` ほか）、テキストの MIME は 「`utf-8`, `utf-16`, or `ascii`」。**`.xlsx` / `.csv` は非対応。**

### B-3. API リファレンス — ランキングの実体はここにしかない
- **Create a model response** https://developers.openai.com/api/reference/resources/responses/methods/create （日付特定不可）

`FileSearch` ツールのスキーマが、**OpenAI が語彙／疎検索を出荷していることの機械可読な決定的証拠**である:
- `ranking_options: optional object { hybrid_search, ranker, score_threshold }` — 「Ranking options for search.」
- `hybrid_search: optional object { embedding_weight, text_weight }` — **「Weights that control how reciprocal rank fusion balances semantic embedding matches versus sparse keyword matches when hybrid search is enabled.」**
  - `embedding_weight: number` — 「The weight of the embedding in the reciprocal ranking fusion.」
  - `text_weight: number` — 「The weight of the text in the reciprocal ranking fusion.」
- `ranker: optional "auto" | "default-2024-11-15"` — 「The ranker to use for the file search.」
- `score_threshold: optional number` — 「a number between 0 and 1. Numbers closer to 1 will attempt to return only the most relevant results, but may return fewer results.」
- `max_num_results: optional number` — 「between 1 and 50 inclusive」

- **Search vector store** https://developers.openai.com/api/reference/resources/vector_stores/methods/search （日付特定不可）
- `ranking_options: optional object { ranker, score_threshold }` — **ここには `hybrid_search` がない。**
- `ranker: optional "none" | "auto" | "default-2024-11-15"` — **「Enable re-ranking; set to `none` to disable, which can help reduce latency.」**
- `rewrite_query: optional boolean` — 「Whether to rewrite the natural language query for vector search.」

**ドキュメント間の不整合3点（いずれも raw ページで確認済み）**: (a) retrieval ガイドは ranker を `default-2024-08-21` と書き、2つの API リファレンスは `default-2024-11-15` と書いている。(b) `ranker: "none"` は vector store search エンドポイントにあるが Responses の `file_search` ツールにはない。(c) `hybrid_search` は Responses の `file_search` ツールにあるが vector store search エンドポイントにはない。

**含意（本プロジェクトに直結）**: **再ランクは OpenAI のマネージド検索でも分離可能な実在の段であり、しかも「切る」ほうを明示的に書く設計＝既定でオンである。** 「再ランクは古い」という見方と逆。また、ハイブリッドの重み調整は Responses の `file_search` ツール経由でしか届かない。

### B-4. Embeddings ガイド
- URL: https://developers.openai.com/api/docs/guides/embeddings （日付特定不可）

- **2026-10-08 時点で、2024年1月の v3 ファミリより新しい埋め込みモデルは存在しない。** モデル索引（https://developers.openai.com/api/docs/models）には3つだけ: `text-embedding-3-large`（「Most capable embedding model」）、`text-embedding-3-small`、`text-embedding-ada-002`（「Older embedding model」）。
- 次元: 「the length of the embedding vector is `1536` for `text-embedding-3-small` or `3072` for `text-embedding-3-large`」。最大入力はいずれも8,192トークン。
- MTEB（条件としてベンチ名を明記）: 3-small **62.3%** / 3-large **64.6%** / ada-002 **61.0%**。1ドルあたりのページ数は 62,500 / 9,615 / 12,500。
- Matryoshka: 「on the MTEB benchmark, a `text-embedding-3-large` embedding can be shortened to a size of 256 while still outperforming an unshortened `text-embedding-ada-002` embedding with a size of 1536.」推奨は 「using the `dimensions` parameter when creating the embedding is the suggested approach」。
- 距離: 「We recommend cosine similarity. The choice of distance function typically doesn't matter much. OpenAI embeddings are normalized to length 1」。
- ANN: 「For searching over many vectors quickly, we recommend using a **vector database**.」
- 陳腐化の注記: 「the `text-embedding-3-large` and `text-embedding-3-small` models lack knowledge of events that occurred after September 2021.」

**含意**: OpenAI は埋め込みスタックを約2年9か月更新しておらず、**自前構築パイプラインで埋め込みと語彙索引を組み合わせることについての助言は一切ない。** 本プロジェクトの日本語用密モデル（ruri-v3-310m は JMTEB Retrieval で text-embedding-3-large を **+7.41**、Avg で **+3.27** 上回る。§D-2）という選択は、この停滞に照らしても妥当。

### B-5. Deep Research のアーキテクチャ
- URL: https://developers.openai.com/api/docs/guides/deep-research （日付特定不可。ページ自身に廃止告知があり、`o3-deep-research` / `o4-mini-deep-research` の停止日を **2026-07-23**、代替を `gpt-5.6-sol` としている）

- 「You must include at least one data source: web search, remote MCP servers, or file search with vector stores.」
- **コスト制御の主役はツール呼び出し予算**: 「You can also use the `max_tool_calls` parameter… to control the total number of tool calls (like to web search or an MCP server) that the model will make before returning a result. **This is the primary tool available to you to constrain cost and latency** when using these models.」
- マネージド検索のチューニング禁止（重要）: 「**Deep research models only support the required parameters for the file search tool, namely `type` and `vector_store_ids`.** You can attach multiple vector stores at a time, with a current maximum of two vector stores.」→ `ranking_options`・`hybrid_search`・`max_num_results` はすべて使えない。
- **自前コーパスに対するエージェント検索の契約は「2ツール」**: 「your MCP server must provide: A `search` tool that takes a query and returns search results. A `fetch` tool that takes an id from the search results and returns the corresponding document.」／「The model is optimized to call data sources exposed through this interface and **doesn't support tool calls or MCP servers that don't implement this interface**.」承認は 「the approval mode for MCP tools must have `require_approval` set to `never`. Since both the search and fetch actions are read-only, human-in-the-loop reviews add less value.」
- 運用: 「we recommend using background mode… they can take tens of minutes to complete tasks.」
- なお公開時のブログ本体は403で開けなかったが、OpenAI の CDN に PDF スナップショットがあり（https://cdn.openai.com/API/docs/deep_research_blog.pdf 、フッタに **February 2, 2025**）、「conducts multi-step research on the internet for complex tasks. It accomplishes in tens of minutes what would take a human many hours.」「find, analyze, and synthesize hundreds of online sources」とある。**ただしこの PDF に検索アーキテクチャ（索引・ランキング・キーワード／埋め込みの機構）の記述はない。**

**含意（本プロジェクトに直結）**: **OpenAI 自身のエージェント検索の抽象は意図的に最小で、`search` + `fetch` + 呼び出し予算である。** 本プロジェクトの2ツール構成（`search_knowledge` / `grep_knowledge`）はこの形と同じ粒度。さらに Deep Research は**ランキングのチューニングを意図的に禁じている**＝エージェント側に判断を集め、検索は固定という設計。

### B-6. GPT-5 系の prompting guide — 検索回数と停止条件
これが「何回検索させるか・いつ止めるか」についての OpenAI の最も濃い公式資料である。

**GPT-5 prompting guide** https://developers.openai.com/cookbook/examples/gpt-5/gpt-5_prompting_guide — **2025-08-07**（registry.yaml）
OpenAI が推奨するプロンプトブロック（verbatim）:
```
<context_gathering>
Goal: Get enough context fast. Parallelize discovery and stop as soon as you can act.

Method:
- Start broad, then fan out to focused subqueries.
- In parallel, launch varied queries; read top hits per query. Deduplicate paths and cache; don't repeat queries.
- Avoid over searching for context. If needed, run targeted searches in one parallel batch.

Early stop criteria:
- You can name exact content to change.
- Top hits converge (~70%) on one area/path.

Escalate once:
- If signals conflict or scope is fuzzy, run one refined parallel batch, then proceed.

Loop:
- Batch search → minimal plan → complete task.
- Search again only if validation fails or new unknowns appear. Prefer acting over more searching.
</context_gathering>
```
- 数値予算のパターン: 「If you're willing to be maximally prescriptive, you can even set fixed tool call budgets」→ 「- Search depth: very low」「- Bias strongly towards providing a correct answer as quickly as possible, even if it might not be fully correct.」「- Usually, this means an absolute maximum of 2 tool calls.」
- **逃げ道（escape hatch）の原則**: 「When limiting core context gathering behavior, it's helpful to explicitly provide the model with an escape hatch… like `"even if it might not be fully correct"`.」
- ツール別の不確実性しきい値: 「in a coding setup, the delete file tool should have a much lower threshold than a grep search tool.」
- **アンチパターン（Cursor の事例）**: 「Be THOROUGH when gathering information. Make sure you have the FULL picture before replying.」というプロンプトは 「counterproductive with GPT-5… On smaller tasks, this prompt often caused the model to **overuse tools by calling search repetitively**, when internal knowledge would have been sufficient.」
- 数値（条件つき）: 「we observed **Tau-Bench Retail score increases from 73.9% to 78.2%** just by switching to the Responses API and including `previous_response_id` to pass back previous reasoning items into subsequent requests.」（条件: Tau-Bench Retail、GPT-5、Chat Completions → Responses API）

**GPT-5.1 Prompting Guide** https://developers.openai.com/cookbook/examples/gpt-5/gpt-5-1_prompting_guide — **2025-11-13**
- **ベクトルストアを名指しした並列化の推奨**: 「When scanning a codebase or **retrieving from a vector store**, enabling parallel tool calling and encouraging the model to use parallelism within the tool description is a good starting point.」推奨文面は 「Parallelize tool calls whenever possible. Batch reads (read_file) and edits (apply_patch) to speed up the process.」
- 「GPT-5.1 will pay very close attention to the instructions you provide, including guidance on tool usage, parallelism, and solution completeness.」
- 「`none` forces the model to never use reasoning tokens… **Importantly, developers can now use hosted tools like web search and file search with `none`.**」
- 接地の強制例: 「For any event with more than 30 attendees, always call at least one search tool to ground recommendations in realistic options.」

**GPT-5.2 Prompting Guide** https://developers.openai.com/cookbook/examples/gpt-5/gpt-5-2_prompting_guide — **2025-12-11**
- 既知の退行: 「**Tool efficiency trade-offs:** Takes additional tool actions in interactive flows compared with GPT-5.1, can be further optimized via prompting.」
- ツール記述: 「Describe tools crisply: **1–2 sentences** for what they do and when to use them.」「Encourage parallelism explicitly for scanning codebases, **vector stores**, or multi-entity operations.」「Prefer tools over internal knowledge whenever: You need fresh or user-specific data… You reference specific IDs, URLs, or document titles.」
- **調査の深さの指定**: 「**Specify the research bar up front:** Tell the model how you want to perform search… Explicitly state how far to go, for instance: that **additional research should continue until marginal value drops**.」
- 推奨 `<web_search_rules>`: 「Research all parts of the query, resolve contradictions, and follow important second-order implications until further research is unlikely to change the answer.」
- **OpenAI の全資料中で最も明確な「探し続ける／止める」基準**: 「Start with multiple targeted searches. Use parallel searches when helpful. **Do not ever rely on a single query.**」／「Begin broad enough to capture the main answer and the most likely interpretations. Add targeted follow-up searches to fill gaps, resolve disagreements, or confirm the most important claims.」／「Keep iterating until additional searching is unlikely to materially change the answer… **If evidence is thin, keep searching rather than guessing.**」／「Only stop when all are true: You answered the user's actual question and every subpart. You found concrete examples and high-value adjacent material. You found sufficient sources for core claims」
- **検索テキストのコンテキスト管理**（`### 3.3 Long-context and recall`）: 「For long-context tasks, the prompt may benefit from **force summarization and re-grounding**. This pattern reduces 'lost in the scroll' errors and improves recall over dense contexts.」具体策: 「For inputs longer than ~10k tokens… First, produce a short internal outline of the key sections relevant to the user's request. Re-state the user's constraints explicitly… In your answer, **anchor claims to sections** ('In the "Data Retention" section…') rather than speaking generically.」
- compaction: 「GPT-5.2 with Reasoning supports response compaction via the `/responses/compact` endpoint. Compaction performs a loss-aware compression pass over prior conversation state…」

**含意（本プロジェクトに直結）**: 2025-08 と 2025-12 で**強調が反転している**。GPT-5 では「探しすぎ」が失敗モードで固定予算・早期停止が処方。GPT-5.2 では「限界価値が落ちるまで続けよ」が処方。共通するのは **(a) 単一クエリに頼るな、(b) 並列に複数クエリを投げよ、(c) 停止条件を明文で与えよ**。さらに「答えをセクション名に紐づけて述べさせる（anchor claims to sections）」は、**本プロジェクトの見出しパンくず付きチャンクと噛み合う**。

### B-7. Cookbook — RAG 関連ノートブック
**Using file search tool in the Responses API（PDF に対する RAG）** https://cookbook.openai.com/examples/file_search_responses — registry 日付 **2025-03-11**、`examples/File_Search_Responses.ipynb` への最終コミット **2025-08-06**
- **マネージド file_search がハイブリッドであることを平文で述べた唯一の OpenAI 文書**: 「They all have different relevancy score that are calculated by **our ranker which uses hybrid search**.」
- 自前構築との対比: 「One of the most adopted options as of now is parsing your PDF, defining your chunking strategies, uploading those chunks to a storage provider, running embeddings on those chunks of texts and storing those embeddings in a vector database. And that's only the setup… This is where file search — a hosted tool you can use in the Responses API — comes in.」
- **実測値（条件つき）**: データセットは openai.com/news から収集した PDF 群。評価セットは LLM 生成（1文書1問）、生成器は `gpt-4o-mini`、`k=5`（`max_num_results=k`）。0.9048 = 19/21 の粒度から21問と推定される。
  - **Recall@5 = 0.9048 / Precision@5 = 0.9048 / MRR = 0.9048 / MAP = 0.8954**
  - 自己申告の留保: 「This is an imperfect approach and we'll always recommend to have a **human-verified evaluation dataset** for your own use-cases… some of the questions generated might be generic…」
  - 出力に現れたチャンクスコアの上限帯: 0.981, 0.952, 0.940, 0.910, 0.904, 0.887, 0.845（`score_threshold` の校正に使える）
- **自前の密／BM25 パイプラインとのベースライン比較はない。OpenAI のスタック上でハイブリッド対密のみを定量比較した記述は見つからなかった。**

**Multi-Tool Orchestration with RAG approach using OpenAI's Responses API** https://developers.openai.com/cookbook/examples/responses_api/responses_api_tool_orchestration — **2025-03-28**
- 「It demonstrates how to implement a Retrieval-Augmented Generation (RAG) approach that intelligently routes user queries to the appropriate in-built or external tools.」
- **自前検索の経路は純粋に密のみ**: Pinecone serverless + `MODEL = "text-embedding-3-small"`。**キーワード索引・BM25・ハイブリッド・リランカーはノートブック内のどこにも存在しない。**
- 含意: **OpenAI の2025年の旗艦 DIY-RAG 参照実装は密のみ。これは意味のある沈黙である。**

**Temporal Agents with Knowledge Graphs** https://developers.openai.com/cookbook/examples/partners/temporal_agents_with_knowledge_graphs/temporal_agents — **2025-07-22**
- グラフ上の多段エージェント検索。フォールバック挙動の記述: 「the initial query to the knowledge graph returned no information… Rather than failing silently, the system pivoted to an alternative source—the strategy content—and successfully located the missing information.」
- ストレージ選択表では**自社ではなく第三者のハイブリッド能力**を推奨: Weaviate 「Hybrid queries (metadata + vector), modular」、Qdrant 「Simple setup, good hybrid query support」。※ここでの「hybrid」は主にメタデータ＋ベクトルで、BM25＋密ではない。

**Build a prior authorization review assistant with the OpenAI Agents SDK and Amazon Bedrock AgentCore** https://developers.openai.com/cookbook/examples/partners/aws/policy_to_review_prior_authorization_agents_sdk_agentcore — **2026-08-10**（AWS パートナー執筆、OpenAI Cookbook 上で公開）
- 「Retrieve matching CMS policy text with **managed hybrid search and reranking**, then validate its identity, source, and score.」
- 「Retrieval combines **keyword and semantic matching** and applies the service-managed reranker after the application supplies exact policy-applicability filters.」
- **OpenAI が公開した中で、語彙検索の根拠に最も近い2026年の記述（verbatim）**: 「**Hybrid retrieval improves recall for exact identifiers and related clinical language**, but ranked passages do not prove that every dependency, exclusion, or cross-reference across a policy corpus has been found. A production adjudication system that must evaluate those relationships exhaustively should add a governed policy graph.」
- ⚠️ **引用上の留保**: ここでのハイブリッド検索とリランカーは **Amazon Bedrock Knowledge Bases の機能であって OpenAI のものではない。** 一次公開は OpenAI だが、記述対象は第三者スタックである。

**2025〜2026年の OpenAI 自身によるハイブリッド検索／再ランクのノートブックは存在しない。** Cookbook の該当物はすべて2023〜2024年でベンダー固有（Weaviate hybrid search **2023-02-13**、Redis hybrid VSS **2023-05-11**、Azure AI Search **2023-09-11**、Azure AI Search + GPT Actions **2024-07-08**）。再ランク系も「Question answering using a search API and re-ranking」**2023-06-16**、「Search reranking with cross-encoders」**2023-06-28** と古い。

### B-8. Evals（評価）
- **Working with evals** https://developers.openai.com/api/docs/guides/evals （日付特定不可）
- 「Evaluations (often called **evals**) test model outputs to ensure they meet style and content criteria that you specify.」3段構成: タスク記述 → テスト入力で実行 → 結果分析と反復。
- **ページ内の廃止告知（日付あり）**: 「OpenAI is deprecating the Evals platform… **Evals will become read-only for existing users on October 31, 2026, and the platform is scheduled to shut down on November 30, 2026.**」後継は「Datasets」（https://developers.openai.com/api/docs/guides/evaluation-getting-started）。
- **このガイドに検索評価に固有の内容は何もない。Recall@k / nDCG / MRR の指針は見つからなかった。** 公式の検索指標は §B-7 の Cookbook ノートブックのみで、しかも比較ベースラインがない。
- 関連する2025〜2026年の Cookbook evals 資料（registry.yaml の日付）: 「Evals API Use-case - Web Search Evaluation」**2025-06-09**、「Building resilient prompts using an evaluation flywheel」**2025-10-06**、「**Macro Evals for Agentic Systems**」**2026-05-19**、「Moving from OpenAI Evals to Promptfoo」**2026-06-03**。

**含意**: 検索評価の方法論については、**OpenAI より Anthropic（`Demystifying evals for AI agents`、2026-01-09）のほうが具体的である。** 本プロジェクトは後者を参照すべき。

### B-9. 周辺の2026年コンテキスト管理ドキュメント
- **Tool search** https://developers.openai.com/api/docs/guides/tools-tool-search （日付特定不可）: 「Tool search allows the model to dynamically search for and load tools into the model's context as needed… **may help reduce overall token usage and cost**. For optimal cost and latency, tool search is designed to **preserve the model's cache**. When new tools are discovered by the model, they are injected at the end of the context window.」／「In the Responses API, only `gpt-5.4` and later models support `tool_search`.」／「we recommend using namespaces or MCP servers when possible.」／「**aim to keep each namespace to fewer than 10 functions** for better token efficiency and model performance.」
- **Compaction** https://developers.openai.com/api/docs/guides/compaction （日付特定不可）: 「you can use compaction to reduce context size while preserving state needed for subsequent turns.」`context_management` の `compact_threshold` でサーバ側実行。「It is opaque and not intended to be human-interpretable.」「server-side compaction is ZDR-friendly when you set `store=false`.」
- **Rethinking skills and prompts for GPT-6 Astra** https://developers.openai.com/blog/rethinking-skills-and-prompts-for-gpt-6-astra （日付特定不可）: 「Reading a skill takes up context, bringing you closer to compaction and introducing guidance that may not apply to the task. For skills with multiple workflows, **make the root document a minimal router that points to supporting docs and scripts**.」／「**Prompting the model to read files before every edit is a great way to burn context and slow work down.**」悪い例「Before every edit, read architecture.md, database.md, and deployment.md.」良い例「Use architecture.md for service boundaries, database.md for schema changes, and deployment.md when preparing a deployment.」
- **Assistants API** https://developers.openai.com/api/docs/assistants/migration （日付特定不可）: 「**The Assistants API was officially sunset on August 26, 2026, and is no longer available.** Use the Responses API for new integrations.」旧 Assistants 版の file_search ドキュメントは**消滅している**（`/api/docs/assistants/tools/file-search` は 404）。移行ガイドは file_search や vector store に触れていない。

**含意（本プロジェクトに直結）**: 「ルート文書を最小のルータにし、補助文書を指し示せ」という指針は、**本プロジェクトの14編 Markdown ＋ 目次常駐による編ルーティング**（§4.4）と同じ発想。「毎回ファイルを読ませるな」は、検索結果を無条件に大量投入しない設計を支持する。

### B-10. ChatGPT Enterprise Prompting Guide — プロンプト水準での検索戦略
- URL: https://developers.openai.com/cookbook/examples/chatgpt/chatgpt_prompt_guide/chatgpt_prompt_guide — **2026-04-27**

社内アプリ検索の「Excellent prompt」が、実質的に**手書きの検索ランキング方針**になっている。本プロジェクトの「正本判定」問題（C01 型）に直接響くので全文引く。
- 「You are an expert internal knowledge navigator. Your job is to find the **most authoritative and up-to-date** internal answer, **reconcile conflicts across documents**, and cite exactly where each key point comes from.」
- 「## Search strategy (do this in order) 1) Find the canonical handbook/policy doc for PTO 2) Find recent updates and amendments to the PTO policy 3) Find clarifications and edge cases」
- 「## Source ranking rules Prioritize in this order: 1) HR/People Ops owned handbook or policy repository (**source of truth**) 2) Official HR announcements that link to the policy 3) HR FAQs / manager guides that clarify edge cases. **De-prioritize personal notes, outdated slide decks, or duplicated wiki pages.**」
- 「## Conflict handling If two docs disagree: **Prefer the most recent HR-owned doc OR the doc that explicitly says it is the source of truth**; Call out the discrepancy and recommend which doc should be treated as current.」

**含意（本プロジェクトに直結・重要）**: 本プロジェクトの残存失敗 C01（「公園の面積」で正本が01編なのに02編のチャンクが上位に来る）は、**検索精度の問題ではなく「正本ランキング方針」の問題**である。OpenAI の2026年の処方は、それを**検索器ではなくプロンプトで解く**ことである（「どの文書が source of truth か」「矛盾したらどちらを採るか」を明文で与える）。これは本プロジェクトで即実装できる。

### B-11. 確認できなかったもの（OpenAI 側）
- **`openai.com/index/*` と `help.openai.com/*` はこの環境から HTTP 403 で開けなかった。** 規律に従いスニペットからの記載はしていない。未確認のまま残るのは: `introducing-company-knowledge`（企業向け検索アーキテクチャの記事）、`inside-our-in-house-data-agent`、`introducing-deep-research` の現行ページ、ChatGPT のリリースノート。
- **「Company knowledge」の検索内部仕様について、一次ページを1つも確認できなかった。** `developers.openai.com` 側にも記述はない。
- **`hybrid_search` の既定値が不明。** `ranking_options` を省略したときハイブリッドが有効かどうかの記述は見つからなかった。
- **ハイブリッドの重みの推奨値がない。** `embedding_weight` / `text_weight` に推奨値・既定値・実例はドキュメント／Cookbook のどこにもない。
- **ranker 名の不整合が未解決**（`default-2024-08-21` 対 `default-2024-11-15`）。説明する changelog は見つからなかった。
- **Responses の `file_search` ツールで再ランクを切れるかが不明**（`ranker: "none"` は vector store search 側にしか文書化されていない）。
- **「agentic search」という専用ドキュメントは存在しない。** 近いのは Deep research / Web search / Tool search / Retrieval ガイド。

### B-12. OpenAI の「沈黙」の検証（本調査で行った網羅的確認）
主張の強度のため、全文検索による確認を行った。
- `developers.openai.com/api/llms-full.txt`（**5.35MB、865の文書見出し**）を `bm25|lexical|sparse retriev|hybrid search|hybrid_search|rank fusion|rerank` で検索 → **ヒットは1件のみ**（§B-1 の Ranking の1文）。**「BM25」という文字列は OpenAI の API ドキュメントに1度も出現しない。**
- `developers.openai.com/blog/llms-full.txt`（**404KB、全30記事**）に対する同じ検索 → **検索の文脈での bm25 / hybrid / lexical / keyword / rerank のヒットはゼロ。**
- `openai-cookbook` リポジトリ全体（**275ノートブック + 161 Markdown**）を `bm25` で検索 → ヒットするのは第三者／ベンダーのノートブック（Weaviate 等）のみ。

---

## C. 両社は「語彙検索（lexical / sparse / BM25）」をどう扱っているか — 本調査の核心

問いは「**2026年時点で、フロンティアラボは語彙チャネルの併用を推奨しているのか、不要と言っているのか**」である。明示的な記述を引用つきで集め、曖昧な場合は曖昧と書く。

### C-1. 一覧表 — 明示的な記述の全数

| # | 出典 | 日付 | 語彙検索について何と言っているか |
|---|---|---|---|
| 1 | Anthropic『Introducing Contextual Retrieval』 | **2024-09-19** | **明確に併用を推奨**。「RAG solutions can more accurately retrieve the most applicable chunks by **combining the embeddings and BM25 techniques**.」 |
| 2 | Anthropic『Introducing advanced tool use』／Tool search tool docs | **2025-11-24**（docs は2026-10時点で現役） | **BM25 をサーバ既定として出荷**。「The Claude Developer Platform provides **regex-based and BM25-based search tools out of the box**, but you can also implement custom search tools using embeddings or other strategies.」型名 `tool_search_tool_bm25_20251119` |
| 3 | Anthropic Cookbook『MongoDB Atlas with Claude Managed Agents』 | **2026-06-22** | **語彙チャネルの役割を明言**。全文検索（BM25）は「Keyword and phrase matching over text fields — **this is what catches the exact names, IDs, and codes that embeddings blur.**」ハイブリッドは `$rankFusion` による RRF |
| 4 | Anthropic Academy『A Multi-index RAG pipeline』 | **日付表記なし** | **密＋BM25＋RRF を教えている**。「Combines semantic understanding with exact keyword matching」、この構成は「delivers significantly more robust retrieval than either method alone」 |
| 5 | Anthropic Cookbook『Tool search with embeddings』 | **2025-11-24** | **埋め込み版レシピ自身が BM25 併用を次手に挙げる**。「implement **hybrid search combining semantic and keyword matching (BM25)**」 |
| 6 | OpenAI API Reference（Responses `file_search`） | ページ上日付不可 | **疎キーワードの RRF 融合をスキーマに明記**。「Weights that control how reciprocal rank fusion balances semantic embedding matches versus **sparse keyword matches** when hybrid search is enabled.」 |
| 7 | OpenAI『Retrieval』ガイド `### Ranking` | ページ上日付不可 | 同趣旨を1文で。「…balances semantic embedding matches vs. **sparse keyword matches**. Increase the former to emphasize semantic similarity, increase the latter to emphasize textual overlap」 |
| 8 | OpenAI『File search』ツールガイド | ページ上日付不可 | 「retrieve information… through **semantic and keyword search**」（この1文のみ） |
| 9 | OpenAI Cookbook『file search in Responses API』 | **2025-03-11**（最終コミット2025-08-06） | 「relevancy score that are calculated by **our ranker which uses hybrid search**」 |
| 10 | OpenAI Cookbook（AWS パートナー執筆） | **2026-08-10** | 「**Hybrid retrieval improves recall for exact identifiers** and related clinical language」※対象は Amazon Bedrock の機能 |
| — | **撤回・非推奨の記述** | — | **両社いずれにも見つからなかった。** |

### C-2. 「推奨している」と言えるか — 正直な区分

**(a) 実装としては、両社ともハイブリッドを出荷している（事実、2026年現役）。**
- Anthropic: Tool Search Tool のサーバ既定が regex と BM25 のみ。埋め込みはクライアント側 custom。2025年11月に新規設計された API が BM25 を既定に選んでいる。
- OpenAI: マネージド `file_search` が RRF で疎キーワードと埋め込みを融合し、重みが API で露出している。
- **「BM25 は古い技術」という前提が正しければ、どちらも起こらない。**

**(b) 設計推奨としては、両社とも2025〜2026年に新規の明文を出していない。**
- Anthropic の明文の推奨は **2024-09-19** が最後。engineering 記事**全25本の目録を取得して確認**した結果、retrieval を主題にした記事はそれ1本のみで、以降に更新・撤回・続報はない。
- OpenAI は API ドキュメント全文（5.35MB）に「BM25」が1度も出現せず、ハイブリッドの言及は1文のみ。**自前構築パイプラインに語彙索引を足せという推奨はどこにもない。** 2025年の旗艦 DIY-RAG 参照実装（Cookbook、2025-03-28）は Pinecone + `text-embedding-3-small` の**密のみ**である。
- 2025〜2026年に OpenAI 自身が書いたハイブリッド検索／再ランクのノートブックは**存在しない**（該当物は2023〜2024年でベンダー固有）。

**(c) したがって正確な記述はこうなる。**
> **2026年時点のフロンティアラボは、ハイブリッド検索を「自社マネージド検索の内部仕様」として扱っており、「顧客への設計推奨」としては明文化していない。語彙チャネルを不要と述べた記述は、両社のどの公式文書にも見つからなかった。**

両社の2025〜2026年の投資方向は、検索スコーリングのアーキテクチャではなく、**エージェント的な多段検索**（Anthropic: Research の multi-step search / OpenAI: Deep Research、`search`+`fetch`、`max_tool_calls`）と**コンテキスト経済**（compaction、tool search、progressive disclosure、memory tool）である。これは「語彙が古い」ことを意味しない。**第1段の検索方式が両社にとって解決済みの前提になっており、関心が上の層に移っているということである。**

### C-3. 再ランクについて（併せて問われるべき点）

「ハイブリッドは古いのでは」という問いには、たいてい「再ランクも古いのでは」が伴う。**結論は否である。**
- **OpenAI**: vector store search の `ranker` は 「**Enable re-ranking**; set to `none` to disable, which can help reduce latency.」— **切るほうを明示的に書く設計、すなわち既定でオン。**
- **Anthropic**（推奨ベンダー Voyage 経由）: `rerank-3`（Voyage blog **2026-09-30**）に「**Highest accuracy. Recommended for most applications.**」。条件は95データセット・9ドメイン・NDCG@10・第1段 retriever 4種（BM25 / OpenAI v3-large / voyage-3-large / voyage-4-large）。
- **Contextual Retrieval**（2024-09-19）でも、再ランクは失敗率を 2.9% → 1.9% に下げる最後の一段として位置づけられている（top-20、150候補→20件）。
- **Pinecone**（2024-12-02）: 再ランクは BEIR で「average improvement of 12% over dense or sparse retrieval alone, and **8% better than score fusion**」。← **融合だけでは足りず、融合後の再ランクに追加価値がある**ことのベンダー側の最もきれいな証拠。
- **ICLR 2026 の理論論文（LIMIT）**は、単一ベクトル密検索の限界に対する処方として **cross-encoder と multi-vector** を名指しし、cross-encoder は LIMIT small を **100% accuracy** で解くと報告している。

**含意**: 本プロジェクトの第3段（bge-reranker-v2-m3、+5pt 実測、+0.7秒）は、2026年の指針の中で**最も強く支持されている層**である。外す候補ではない。むしろ §D-2 の通り**モデルを差し替えるべき層**である。

### C-4. 曖昧なまま残る点（明示的な記述が見つからなかったもの）

正直に列挙する。これらは「推測で埋めない」。
- **両社とも、ハイブリッドの重みをどう選ぶべきかの指針を公開していない。** OpenAI の `embedding_weight` / `text_weight` に推奨値・既定値・実例はない。Anthropic の Cookbook は `semantic_weight=0.8 / bm25_weight=0.2` を**例として**示し「These weights are tunable—experiment to optimize for your use case」と述べるだけ。
- **両社とも、語彙チャネルを足すべき／足さなくてよいコーパス条件を述べていない。** 条件を明文で述べているのは第三者ベンダー（Google 2026-10-07、Azure 2026-08-31）である（§D-1）。
- **両社とも、ハイブリッド対密のみを自社スタック上で定量比較した数値を公開していない。** Anthropic の Contextual Retrieval の数値は Contextual Embeddings 上への BM25 追加が Pass@5 +0.74pt / Pass@10 −0.03pt にとどまり（§A-1）、OpenAI の Cookbook の Recall@5 = 0.9048 には比較ベースラインがない。
- **Anthropic の Claude Code 公式ドキュメントは、vector search / embedding search に肯定も否定もしていない。言及自体が存在しない。**（§A-5。「Anthropic が公式に vector search を否定した」とする二次記事には公式文書上の根拠がない。）
- **日本語・閉じた小規模コーパスにおける語彙チャネルの限界価値を直接測った研究は、本調査では見つからなかった**（§D-3）。したがって**自前の ablation が唯一の正しい判断根拠**であり、本プロジェクトはそれを既に持っている（+7.5pt）。

---

## D. 補足 — 公式以外で一次性の高いもの

### D-1. ベンダー公式ドキュメントにおけるハイブリッド検索・再ランクの位置づけ

**結論を先に書く: 本調査で開いた2025〜2026年のベンダー公式ドキュメントのうち、ハイブリッド検索を撤回・非推奨化したものは1つもなかった。** 唯一「密のみ」で設計されているのは *マネージド RAG 製品*（Google File Search）であり、DIY 向けの検索基盤ドキュメントは例外なくハイブリッドを推奨している。

#### Google（最も明確な2026年の明文）
- **About hybrid search（Vertex AI Vector Search）** https://docs.cloud.google.com/vertex-ai/docs/vector-search/about-hybrid-search — **最終更新 2026-10-07 UTC（本調査の前日）**
  - 理由の明文: 「Semantic search doesn't cover all the possible requirements for information retrieval applications」。失敗するのは **out of domain** のデータ、すなわち 「arbitrary product numbers, new brand names, or proprietary codenames」— 埋め込みモデルが学習時に見ていない語。
  - 推奨する疎アルゴリズム: **TF-IDF、BM25**（「an improved version of TF-IDF」）、**SPLADE**（「takes some semantics for the sparse embedding」）。
  - 適用判断の明文: 「Implement hybrid search when your data includes keywords, codes, or domain-specific terms outside typical embedding model training, combined with semantic search requirements.」
  - RRF の α 規約（**他社と符号が逆なので注意**）: α=1（未指定時）→ **密のみ**、α=0 → **疎のみ**、0.5 で均等。
  - **含意**: ここで挙げられている失敗条件（固有名詞・コード・ドメイン固有語で埋め込みの学習分布外）は、本コーパス（鳥海山周辺の地名・滝名・湧水名・施設名・在来種名）にそのまま当てはまる。**2026年10月7日時点で Google はこれを言っている。**
- **Gemini API Embeddings** https://ai.google.dev/gemini-api/docs/embeddings — 最終更新 **2026-09-17 UTC**。`gemini-embedding-2`（入力8,192トークン、出力128〜3,072次元、推奨 768/1536/3072、マルチモーダル）と `gemini-embedding-001`（入力2,048トークン、テキストのみ）。retrieval 隣接の記述は 「Search reranking: Prioritize the most relevant items by semantically scoring initial results against the query.」のみ。**ハイブリッド・疎・キーワード併用への言及は見つからなかった。**
- **Gemini API File search** https://ai.google.dev/gemini-api/docs/generate-content/file-search — 最終更新 **2026-10-01 UTC**。「File Search uses a technique called **semantic search** to find information relevant to the user prompt. **Unlike standard keyword-based search**, semantic search understands the meaning and context of your query.」**ハイブリッド・疎・キーワード検索への言及なし。Google のマネージド RAG 製品は密のみ。**
- **含意（重要）**: **Google は社内で分裂している。** DIY 基盤のドキュメント（2026-10-07）は「ハイブリッドは必要」と論じ、マネージド製品（2026-10-01）は密のみで出荷している。「Google はハイブリッドを推奨している」と書くときは、**どちらの製品の話かを必ず明示しなければならない。**

#### Microsoft Azure AI Search
- **Hybrid search overview** https://learn.microsoft.com/en-us/azure/search/hybrid-search-overview — ページ front-matter で **ms.date 2026-08-31 / updated 2026-09-01** を確認
  - 「Hybrid search combines the strengths of vector search and keyword search… **Some scenarios, such as querying over product codes, highly specialized jargon, dates, and people's names, perform better with keyword search because it can identify exact matches.**」
  - 「**Benchmark testing on real-world and benchmark datasets indicates that hybrid retrieval with semantic ranker offers significant benefits in search relevance.**」
  - 機構: 全文（BM25）とベクトル（HNSW / exhaustive kNN）を並列実行し RRF で統合。semantic ranker は任意（`queryType=semantic`）。実務上の助言: 「If you're using semantic ranker, set `k` to **50** to maximize its inputs.」
  - RRF 定数: `1/(rank + k)` で 「the algorithm performs best when you set k to a small value, such as **60**」。
  - **「2026年に Microsoft はまだハイブリッドを推奨しているか」への回答: はい。2026-08-31 付の公式ドキュメントで明示的に推奨している。**
- **Azure AI Search: Outperforming vector search with hybrid retrieval and reranking** — **初出 2023-09-18、更新 2023-11-24**
  - ⚠️ **二重の留保つきで引用する。** (a) techcommunity の原ページが本文を返さず、表は**第三者ミラー**（argonsys.com）から読んだ二次確認である。(b) **これは2023年の実験で、埋め込みは Ada-002**。業界で最も引用されるハイブリッド比較表だが、3年古い。
  - 条件: Microsoft 顧客のクエリ／文書ベンチマーク、**512トークン・25%オーバーラップ**、文境界保持、Ada-002、指標 **NDCG@3**、全ベクトル条件で同一チャンク。

| クエリ種別 | Keyword | Vector | Hybrid | Hybrid + Semantic ranker |
|---|---|---|---|---|
| Concept seeking | 39.0 | 45.8 | 46.3 | **59.6** |
| Fact seeking | 37.8 | 49.0 | 49.1 | **63.4** |
| Exact snippet search | 51.1 | 41.5 | 51.0 | **60.8** |
| Web search-like | 41.8 | 46.3 | 50.0 | **58.9** |
| **Keyword queries** | **79.2** | **11.7** | 61.0 | 66.9 |
| Low query/doc term overlap | 23.0 | 36.1 | 35.9 | **49.1** |
| Queries with misspellings | 28.8 | 39.1 | 40.6 | **54.6** |
| Short queries | 53.1 | 38.8 | 53.0 | **63.9** |

  - **含意**: 固有名詞中心のコーパスにとっての核心は **Keyword queries 行**である。ベクトル単独は NDCG@3 **11.7** に崩壊し、キーワード単独は **79.2**。ハイブリッドは 61.0 まで戻すが、**hybrid+semantic ranker（66.9）でもキーワード単独に届かない。** つまり純粋な固有名詞照会では語彙チャネルは「加算的」ではなく**支配的**であり、融合はむしろ足を引っ張る。語彙チャネルを落とすことへの最強の定量的反証。ただし2023年・Ada-002 という条件を必ず併記すること。
  - 併せて: Recall@50 は「文書1つに1ベクトル: 28.2〜28.7%」対「チャンク分割: 45.7〜51.4%」。

#### MongoDB / Voyage AI（Anthropic が公式に推奨しているベンダー）
- **Voyage Rerankers ドキュメント** https://docs.voyageai.com/docs/reranker — **最終更新 2026-09-29**
  - 「it is a common practice to apply a reranker on the top candidates retrieved with embedding-based search (**or with lexical search algorithms such as BM25 and TF-IDF**).」— 語彙検索を正当な第1段として明記。ただし**ハイブリッドの積極推奨ではない**。
  - `rerank-3`（32,000ctx）「Highest accuracy. Recommendation for most applications.」／`rerank-3-lite`「optimized for latency-sensitive application」。
- **rerank-3 発表** https://blog.voyageai.com/2026/09/30/rerank-3/ — **2026-09-30**
  - 条件: **95データセット・9ドメイン**（技術文書・コード・法律・金融・Webレビュー・多言語・長文書・医療・会話）、多言語サブセット51データセット／31言語、指示追従は **MAIR（123タスク）**、指標 **NDCG@10**、第1段retriever4種（**BM25 / OpenAI text-embedding-3-large / voyage-3-large / voyage-4-large**）。
  - **本調査で最も示唆的な数値**: rerank-3 による NDCG@10 の上昇幅は 「**7.65% atop voyage-3-large, 6.38% atop voyage-4-large, 16.67% atop OpenAI v3 large, and 20.33% atop BM25**」。
    - ⚠️ 後2つ（16.67% / 20.33%）は fetch 上で Cohere 比較の文脈にも現れており、**対応関係の確認が未了**。引用前に原文再確認を推奨。
  - 対 `rerank-2.5`: 長文書 +3.35%、全ドメイン平均 +0.96%、コード +2.17%（voyage-3-large 上）、多言語 +0.52%。対 **Cohere Rerank v4.0 Pro**: 平均 +2.72%、長文書 +13.84%。対 **Qwen3-Reranker-8B**: 平均 +3.02%、長文書 +4.95%。
  - 価格: rerank-3 $0.05／rerank-3-lite $0.02 per million tokens。
  - **含意**: **2026年9月末時点でも Voyage は BM25 を第1段retrieverとして評価ハーネスに残している**（引退させていない）。しかも cross-encoder の改善幅は密より BM25 の上でこそ大きい（20.33% 対 6.38%）。これは「安い語彙チャネルを安全に混ぜられるのは再ランクがあるからだ」という本プロジェクトの3段構成の設計根拠を裏付ける。
- **Voyage 4 発表** https://blog.voyageai.com/2026/01/15/voyage-4/ — **2026-01-15**。条件は **RTEB 全29データセット**、8ドメイン、NDCG@10。`voyage-4-large`（MoE）は OpenAI v3 Large 比 平均 **+14.05%**、Cohere Embed v4 比 平均 **+8.20%**。次元 2048/1024/512/256。`voyage-4-nano` は Voyage 初のオープンウェイト。
  - ⚠️ Gemini Embedding 001 との差は fetch が 8.20%（Cohere と同値）を返し、検索スニペットは 3.87% を示した。**未解決のため引用しない。**
  - **語彙／BM25／ハイブリッドへの言及は見つからなかった。** Voyage の埋め込みマーケティングは密対密のみ。
- **MongoDB — How to Perform Hybrid Search** https://www.mongodb.com/docs/atlas/atlas-vector-search/hybrid-search/ — 日付不明
  - 「You can combine results from different search methods, such as a semantic and a full-text search. You can use the `$vectorSearch` for the semantic search and the `$search` for the full-text search results and combine the results by using the **reciprocal rank fusion** technique.」
  - RRF: `reciprocal_rank = 1/(r + rank_constant)`、「You cannot set the value of `rank_constant` and it defaults to **60**.」`$rankFusion`（順位ベース）と `$scoreFusion`（スコアベース、「for a more granular hybrid search where the score matters in addition to the relative ordering」）。
  - 「to reorder the documents in the results based on relevance to the query, you can use the `$rerank` stage after the `$rankFusion` or `$scoreFusion` stage.」
  - **チューニングの明文（本プロジェクトに直結）**: 「MongoDB recommends weighing lexical and vector queries on a **per-query basis** rather than having static weights for all queries to improve the relevance of the results for each query.」
- **MongoDB — Improving Agent Retrieval with Native Reranking and Hybrid Search** — **2026-07-02**
  - 「Hybrid search is now generally available, and native reranking with `$rerank` is available in public preview on Atlas clusters running MongoDB 8.3.」
  - 「**Hybrid search improves the first stage. By combining lexical precision with semantic recall, MongoDB helps applications retrieve a stronger pool of possible matches than text or vector search alone can provide.**」
  - 「`$rerank` improves the second stage. A reranker takes a smaller candidate set and re-scores each query-document pair with a cross-encoder model that evaluates them together, then returns the same documents in a better order.」
  - 「MongoDB native reranking is powered by Voyage AI's rerank-2.5 model, which improves retrieval accuracy by up to 30%*」※条件は 「Voyage instruction-following rerankers on the **MAIR benchmark**; improvement measured over first-stage retrieval」。
  - **含意**: **2026年の一次情報で、本プロジェクトの構成（語彙＋意味 → RRF → cross-encoder）をそのまま「推奨アーキテクチャ」として記述している最も明確な例。** 30% の条件は MAIR であって閉じた日本語コーパスではない点に注意。

#### Cohere
- **Rerank model overview / Best Practices** https://docs.cohere.com/docs/rerank, /docs/reranking-best-practices — **ページに日付表記なし**
  - 現行: **`rerank-v4.0`**（pro / fast、context **32,768**）、`rerank-v3.5` / `rerank-v3.0`（4,096）。最大文書数 10,000。スコアは [0,1] に正規化。
  - 「Rerank models sort text inputs by semantic relevance to a specified query.」「Often used to sort search results returned from an **existing search solution**.」
  - **ハイブリッド検索への明示的な記述は見つからなかった。** BM25・語彙チャネル・retriever の組み合わせについて何も述べていない。
- **Semantic Search with Cohere Models** https://docs.cohere.com/docs/semantic-search-with-cohere — 日付なし
  - 「Semantic search **solves the problem** faced by the more traditional approach of lexical search, which is great at finding keyword matches, but struggles to capture the context or meaning of a piece of text.」
  - 「A high-performance and modern search system **typically includes a reranking stage**, which further boosts the search results.」埋め込みは `embed-v5.0-pro`（「multilingual by default」）。
  - **語彙と意味の併用を推奨する記述はない。** 意味検索を語彙の*代替*として枠づけている。**本調査で見つかった中で最も「密で十分」寄りのベンダー記述。**
- **Elasticsearch and Cohere（統合ガイド）** https://docs.cohere.com/docs/elasticsearch-and-cohere — 日付なし
  - ここでは Cohere も明確にハイブリッドを推奨: 「After the dataset has been enriched with the embeddings, you can query the data using **hybrid search**.」クエリは `bool` の `must` に `multi_match`（語彙、text と title）＋ `should` に `semantic`。
  - 融合後: 「we can use Cohere's Rerank 3 model through the inference API to provide a final, more precise, semantic reranking」。**つまり 語彙＋意味 → 再ランク という本プロジェクトと同形。**
  - ただしこのページは陳腐化している（本文が「Rerank 3」、モデルIDが `rerank-english-v3.0` のまま。製品は v4.0）。
- **Rerank 4 発表** https://cohere.com/blog/rerank-4 — **2025-12-11**。fetch は見出しのみ返した（「Cohere's most powerful reranker yet」）。32K context・BEIR/内部ベンチの nDCG@10 等は **[スニペットのみ・未確認]**。**引用しない。**
- **含意**: **Cohere は社内で一貫していない。** 製品ドキュメントは retriever 非依存（＝ハイブリッドに賛否を示さない）、チュートリアルは「意味が語彙の問題を解決する」と書き、統合ガイドだけが「語彙＋意味＋再ランク」を推奨する。「Cohere がハイブリッドを推奨」と単純化して書くのは不正確。

#### その他のベクトルDB系（いずれも2025〜2026年もハイブリッド推奨）
- **Elastic** https://www.elastic.co/docs/solutions/search/hybrid-search（日付不明）: ハイブリッド＝「full-text search and vector search in one request」、RRF が 「merges rankings from the full-text and vector queries, giving more weight to documents that score well in either one」。推奨経路は `semantic_text` ワークフロー。[スニペット] 「Hybrid search combines lexical and semantic retrieval, whether using dense or **sparse** models」、RRF は 「the best starting point for hybrid search because of its simplicity and **resilience to mismatched score scales**」、線形結合は 「better suited when different retrieval methods return disjoint results」。**ELSER（学習済みスパース）を売っている会社が、2026年もなお語彙＋意味の RRF を best practice としている。**
- **Qdrant** https://qdrant.tech/documentation/search/hybrid-queries/（日付不明）: 「in text search, it is often useful to combine dense and sparse vectors to get the best of both worlds: **semantic understanding from dense vectors and precise word matching from sparse vectors**.」DBSF（Distribution-Based Score Fusion）は3シグマ端点で分布正規化。
  - **判断規則の明文（本プロジェクトに直結）**: 評価セットがあるなら 「Weighted RRF, with weights tuned on a train/val split」、raw スコアを信頼できるなら DBSF、それ以外は 「**RRF (the safe default)**」。→ **本プロジェクトは44問の評価セットを持っているので、Qdrant 自身の規則に従えば「重み付き RRF をスプリットでチューニング」が該当する。**
  - miniCOIL は英語中心。日本語の疎チャネルとしては bge-m3 lexical weights のほうが妥当。
- **Pinecone** https://docs.pinecone.io/guides/search/search-overview（日付不明）: 密は 「for queries where intent and meaning matter more than exact keyword matches」、疎は 「recommended for workflows that use a learned sparse-vector model」。注目すべき一文: 「**For general-purpose keyword and phrase retrieval over text, start with full-text search.**」（＝普通のキーワード需要には学習済みスパースではなく素の全文検索を薦めている）
- **Pinecone — Introducing cascading retrieval** https://www.pinecone.io/blog/cascading-retrieval/ — **2024-12-02**: cascading retrieval（密＋疎＋再ランク）は TREC で密単独比 「up to 48% better performance — and 24% better, on average」。`pinecone-sparse-english-v0` 対 BM25 は TREC DL で nDCG@10 「Up to 44% (average 23%) better」、BEIR で 「up to 24% (8% on average)」。再ランクは BEIR で 「average improvement of **12% over dense or sparse retrieval alone, and 8% better than score fusion**」。立場の明文: 「dense embeddings capture the semantic meaning」「sparse embeddings excel at precise keyword and entity matching. **Together, they ensure broad yet accurate coverage.**」
  - **含意**: 「+8% better than score fusion」は、**融合だけでなく融合後の再ランクに追加価値がある**ことのベンダー側の最もきれいな証拠。本プロジェクトの第3段（+5pt 実測）と整合。
- **Weaviate** https://weaviate.io/hybrid-search: 「Hybrid search in Weaviate combines keyword (BM25) and vector search to leverage both exact term matching and semantic context.」ただしこれは製品ランディングページで、α 既定値や融合方式の詳細・ベンチマーク数値は載っていない。
  - ⚠️ 広く流布している「Weaviate の既定は α=0.75」「密のみ比 26〜31% の NDCG 改善」は **Weaviate 一次ページに追跡できなかった。引用しない。**

### D-2. 2026年の学習済みスパース検索の現状

| 項目 | 2026-10-08 時点の状況 |
|---|---|
| SPLADE の後継 | **SPLADE-v4 は存在しない。** SPLADE-v3（arXiv 2403.06789、2024-03-11、Naver Labs）が依然として参照実装。MS MARCO dev で MRR@10 40超、BEIR の out-of-domain を +2% 改善、「meta-analysis over more than 40 query sets」 |
| 2026年の LSR 研究 | 漸進的改良に移行。CSPLADE（arXiv 2504.10816、v1 2025-04-15／v3 2025-11-06）が 8B LLM バックボーンへのスケール、Rescaling MLM-Head（arXiv 2606.18811、2026-06-17）が ModernBERT/Ettin 級バックボーンでの SPLADE 安定化、IDF-aware inference-free（arXiv 2411.04403、v2 2025-07-01）が BEIR で既存 SOTA inference-free を **+3.3 NDCG@10**・レイテンシ **BM25 の1.1倍** |
| bge-m3 | arXiv 2402.03216、v1 2024-02-05、**v5 2025-12-12（＝現在も更新中）**。密＋疎＋multi-vector を1モデルで統合、100言語超、8,192トークン |
| ColBERT 系（後期相互作用） | ColBERTv2 の後継は**小型化方向**。mxbai-edge-colbert-v0（arXiv 2510.14880、2025-10-16）は **17M / 32M パラメータ**で「outperforming ColBERTv2 on common short-text benchmarks (BEIR)」。**日本語版はない** |
| JaColBERT（日本語） | **JaColBERTv2.5 が最新。v2.6 も v3 も存在しない**（明示的に検索して確認）。arXiv 2407.20750、2024-07-30、Benjamin Clavié。自然言語処理（JNLP）Vol.32 No.1（2025）に学術誌版。著者はその後 mxbai-edge-colbert / Latent Terms に移っている |
| 日本語の学習済みスパース | `hotchpotch/japanese-splade-v2` より新しいものは見つからなかった |

**JaColBERTv2.5 の実測表（本プロジェクトに最も近い日本語比較）**
「JaColBERTv2.5, with only **110 million parameters** and trained in **under 15 hours on 4 A100 GPUs**, significantly outperforms all existing methods across all common benchmarks, reaching an average score of **0.754**, significantly above the previous best of **0.720**.」（要旨は 0.754、本文 Table 9 の平均は 0.752。個別値は表を引くこと）

| モデル | JSQuAD R@3 | MIRACL nDCG@10 | JQaRA nDCG@10 | JaCWIR MAP@10 | ESCI nDCG@10 | 平均 |
|---|---|---|---|---|---|---|
| **JaColBERTv2.5** | 0.974 | 0.778 | 0.618 | 0.928 | 0.462 | **0.752** |
| JaColBERTv2.4 | 0.973 | 0.757 | 0.601 | 0.929 | 0.463 | 0.745 |
| JaColBERTv2 | 0.968 | 0.667 | 0.585 | 0.919 | 0.462 | 0.720 |
| **BGE-M3（密のみ）** | 0.939 | 0.728 | 0.539 | 0.864 | 0.399 | 0.694 |
| **BGE-M3（all＝密+疎+multi）** | 0.958 | 0.752 | 0.576 | 0.906 | 0.380 | **0.714** |
| mE5-large | 0.953 | 0.706 | 0.554 | 0.876 | 0.320 | 0.682 |

- ⚠️ 流布している誤読の訂正: 「JQaRA nDCG@10 0.973 / MIRACL Recall@5 0.462」という数値はスニペット上に出回っているが、実際には **JSQuAD R@3（0.974）と ESCI nDCG@10（0.462）の列**である。上表を使うこと。
- **本プロジェクトに直結する読み**: この論文自身の表で、**BGE-M3 の「all」（疎＋multi-vector を点けた状態）が密のみを日本語5データセット中4つで上回っている**（JSQuAD 0.958 vs 0.939、MIRACL 0.752 vs 0.728、JQaRA 0.576 vs 0.539、JaCWIR 0.906 vs 0.864）。負けるのは ESCI（0.380 vs 0.399）のみ。平均 0.714 対 0.694、すなわち**日本語で語彙／multi-vector チャネルを点けることによる +2.0ポイント**。

**bge-m3 論文（HTML v5）の MIRACL nDCG@10 — 日本語列が核心**

| モード | MIRACL 平均 | **MIRACL ja** |
|---|---|---|
| BM25 | 31.9 | 31.2 |
| Dense | 69.2 | **72.8** |
| Sparse | 53.9 | **56.1** |
| Multi-vec | 70.5 | **74.5** |
| **Dense+Sparse** | 70.4 | **73.9** |
| **All** | 71.5 | **75.2** |

- 論文の明文: 「the sparse retrieval functionality (Sparse) is also effectively trained by M3-Embedding, as it outperforms the typical BM25 methods in all languages」「the collaboration of dense and sparse method (Dense+Sparse) leads to a further improvement over each individual method.」
- **含意（正直な効果量）**: 日本語 MIRACL で、密に bge-m3 の疎チャネルを足すと **+1.1 nDCG@10（72.8→73.9）**、3チャネル全部で **+2.4（→75.2）**。**つまり開放ドメインの日本語ベンチでは、疎チャネルの*ランキング*寄与は「正だが小さい」。** 一方、本プロジェクトの自前実測は **+7.5pt（recall@4k字 0.825→0.900）** で1桁大きい。この差こそが「閉じた固有名詞中心の日本語コーパス」という条件の効果であり、**開放ドメインのベンチ数値を根拠に判断してはいけない**ことを示している。

**日本語の密／BM25／SPLADE 3方向 RRF 比較（本調査で見つかった最も直接的な日本語実験）**
- https://zenn.dev/taimo/articles/28a1d0eccbc199 — **2026-04-19**。※ベンダーでも査読論文でもない**個人エンジニアのブログ**。一次実験としての価値で採録し、その旨を明記する。
- 条件: Elasticsearch 9.4.0 Serverless、密＝`text-embedding-3-large`（3072次元）、語彙＝**kuromoji 形態素解析器による BM25**、疎＝`hotchpotch/japanese-splade-v2`、JMTEB 検索11タスク、指標 nDCG@10。

| 方式 | Jaqket | MrTyDi | GovFaqs | TitleAbs | TitleIntro | AbsIntro | AbsArticle | JaCWIR | MIRACL | Mintaka | MultiLongDoc |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **3方向（密+語彙+SPLADE）RRF** | 0.7716 | 0.7764 | 0.7034 | **0.9825** | 0.9243 | 0.9728 | 0.9722 | 0.9591 | 0.9496 | 0.2320 | 0.4948 |
| 密のみ | 0.6065 | 0.8171 | 0.7119 | 0.9666 | **0.9542** | **0.9934** | 0.9238 | 0.9210 | 0.9326 | **0.3930** | 0.3791 |
| BM25 のみ | 0.7829 | 0.5974 | 0.5996 | 0.9633 | 0.9435 | 0.9905 | **0.9942** | 0.9624 | 0.8502 | 0.1143 | **0.5991** |
| SPLADE のみ | **0.8003** | **0.8566** | **0.7152** | 0.9752 | 0.8021 | 0.9028 | 0.8998 | **0.9794** | **0.9858** | 0.2040 | 0.3416 |

- 著者の結論: 3方向ハイブリッドは 「achieved the best aggregate RRF score (0.1736) with worst-case ranking of 4th across all tasks, demonstrating how stable the method becomes even when query patterns are unpredictable」が、「sacrifices peak performance for consistency」（Mintaka で密 0.393 対 3方向 0.232）。推奨は 「for general-purpose RAG and agent memory search where query tendencies cannot be predicted beforehand, 3-way hybrid with RRF offers stable operation, while **domain-fixed scenarios benefit from single-method selection**」。
- **本プロジェクトにとって最重要のニュアンス**: 日本語データでは**どのチャネルも全勝しない**（密が4タスク、BM25 が2タスク、SPLADE が5タスクで首位）。kuromoji BM25 は **Jaqket（0.7829 対 密 0.6065）・AbsArticle（0.9942 対 0.9238）・MultiLongDoc（0.5991 対 0.3791）で密を正面から上回る**。そして **RRF の価値は「ピーク精度」ではなく「分散低減」**である。
  - ただし著者自身の助言は「ドメイン固定なら単一方式の選択が有利」という向きで、**本プロジェクトはまさにドメイン固定**である。recall@5=0.95 という水準を踏まえると、正直な読みは「語彙チャネルは Jaqket／MultiLongDoc 型のクエリに対する**安い保険**であって、一般的な精度レバーではない」になる。

**JMTEB / JMTEB-lite**（評価基盤そのものの現状）
- https://aclanthology.org/2026.lrec-1.588/ — **LREC 2026（2026年5月、Palma de Mallorca）pp. 7423–7434**、Li, Ohagi, Ri, Fukuchi, Shibata, Kawahara。※**[スニペットのみ・本文未取得]**
- 28データセット／5タスク（Retrieval, Reranking, Classification, Clustering, STS）。JMTEB-lite はダウンサンプル版。「A part of JMTEB has already been incorporated into the global MMTEB」。注目点: reranking タスクは 「reranking the top 1,000 documents that were initially retrieved by a **BM25** model」— **日本語の事実上の標準ベンチマークが、2026年の論文でも第1段に BM25 を使っている。**

**HAKARI-Bench**（本プロジェクトが実際に使える評価基盤）
- https://arxiv.org/abs/2606.22778 — **2026-06-22**、**Yuichi Tateno（＝hotchpotch。日本語リランカーの作者）**
- 「reconstructs existing retrieval suites into small datasets (Nano-sets): **35 benchmarks and 551 tasks across 43 languages**」。**BM25・密・疎・後期相互作用・リランカーの5系統**＋効率バリアントを **55モデル**で評価。公式 MTEB retrieval v2 / MMTEB v2 retrieval / 英語 BEIR のランキングに対し Spearman **>0.97**。MIT ライセンス、HF + GitHub。
- **NanoJMTEB-v2（日本語）と NanoMIRACL を含み、日本語はタスク数で上位10言語（551タスク中27）。**
- マクロ nDCG@10 ×100（⚠️ fetch 要約が分散した表から組み立てた値。**引用前に再確認を要する**）: BM25 **50.24**、最良の密（jina-embeddings-v5-small）**64.93**、SPLADE-v3 系の疎 **約34.16**、最良のリランカー（Qwen3-Reranker-0.6B）**68.03**。著者は BM25 を 「a robust baseline even for zero-shot IR」 と評し、551タスク全部で併記している。
- **含意**: **本プロジェクトの問いに対して最も実用的な道具。** 5系統を同一条件で比較でき、日本語を含み、軽量（Nano-sets）。開放ドメインの数値を借りてくるのではなく、**自前コーパスの形で測り直す**ための基盤になる。

**日本語モデルの現状（本プロジェクトの採用モデルの位置）**
- `cl-nagoya/ruri-v3-310m`: **315Mパラメータ**、ベース `sbintuitions/modernbert-ja-310m`、**最大系列長 8192**、出力768次元、**Apache-2.0**。プレフィックス規約は `""`（意味）/`"トピック: "`/`"検索クエリ: "`/`"検索文書: "`。
  - JMTEB: Avg **77.24**、Retrieval **81.89**。text-embedding-3-large 比 **Avg +3.27 / Retrieval +7.41**、multilingual-e5-large 比 **Retrieval +10.91**、sarashina-embedding-v1-1b（1.22B）比 Avg +1.74。**2026年時点で日本語検索用の密モデルとして妥当な選択。**
  - **注目**: Retrieval スコアは **ruri-v3-130m も 81.89 で同値**。310m の Avg 優位は STS／Classification／Clustering から来ており、**検索だけが目的なら 130m が同スコアで42%のパラメータ**。レイテンシ実験の価値あり。
- `cl-nagoya/ruri-v3-reranker-310m`（**本調査で最も費用対効果の高い発見**）: **315M（埋め込み除き236M）**、最大系列長 **8192**、**Apache-2.0**、ベース `cl-nagoya/ruri-v3-pt-310m`（ModernBERT-Ja）。`sentence-transformers` の `CrossEncoder("cl-nagoya/ruri-v3-reranker-310m")` で使え、**プレフィックス不要**。

| モデル | #Param（埋め込み除く） | JQaRA nDCG@10 | JaCWIR MAP@10 | MIRACL Recall@30 |
|---|---|---|---|---|
| **Ruri-v3-reranker-310m** | 315M (236M) | **86.9** | **95.4** | **97.3** |
| **BAAI/bge-reranker-v2-m3**（本プロジェクトの現行） | 568M (303M) | **67.3** | 93.4 | 94.9 |
| Ruri-Reranker-Large | 337M (303M) | 77.1 | 94.1 | 96.1 |
| hotchpotch/japanese-reranker-cross-encoder-large-v1 | 337M (303M) | 71.0 | 93.6 | 91.5 |
| hotchpotch/japanese-bge-reranker-v2-m3-v1 | 568M (303M) | 69.2 | 93.7 | 94.7 |

  - ※この表は cl-nagoya のモデルカード（公開日表記なし、参照日 2026-10-08）で**直接確認済み**。
- hotchpotch（Yuichi Tateno）による独立評価 https://secon.dev/entry/2025/05/08/100000-japanese-reranker-v2/ — **2025-05-08** も同じ順序を支持（JQaRA/JaCWIR/MIRACL/JSQuAD 平均）: ruri-v3-reranker-310m **0.9171** > japanese-reranker-base-v2 0.8930 > … > **bge-reranker-v2-m3 0.8512**。レイテンシの逃げ道は japanese-reranker-tiny-v2（0.8138）／xsmall-v2（0.8699）。なお「この記事はハイブリッド検索や BM25 には触れていない」。
  - **含意**: **別々の2つの2025年評価（モデル作者 cl-nagoya と第三者 hotchpotch）が独立に同じ順位を出し、どちらも ruri-v3-reranker-310m を1位、bge-reranker-v2-m3 を下位に置いている。** しかも ruri-v3-reranker-310m は**パラメータが小さく（568M→315M）、同じ ModernBERT-Ja 系で現行の密モデルと揃い、8192トークン、Apache-2.0**。差分は JQaRA nDCG@10 で **+19.6ポイント（67.3→86.9）**。

### D-3. 「埋め込みだけで十分」vs「語彙併用が必要」— 2026年の対立点

**本調査の結論: 2026年の対立軸は「密 vs 語彙」ではない。「大域的なランク付き検索 vs エージェント的な反復探索」である。** そしてランク付き検索の陣営内では、語彙チャネルの併用はほぼ全会一致に近い。**「語彙チャネルは不要」と主張する信頼できる2025〜2026年の情報源は、本調査では1つも見つからなかった。**

#### 側A: 「語彙／完全一致チャネルは依然として必要」

**A1. On the Theoretical Limitations of Embedding-Based Retrieval** — arXiv 2508.21038、**v1 2025-08-28 / v2 2026-03-12、ICLR 2026 採択**、Orion Weller・Michael Boratko・Iftekhar Naim・Jinhyuk Lee（Google DeepMind + JHU）。コード https://github.com/google-deepmind/limit
- ※本報告者が原論文ページと HTML v2 を直接開いて確認した。
- 中核の定理（要旨 verbatim）: 「the number of top-k subsets of documents capable of being returned as the result of some query is **limited by the dimension of the embedding**」。「we demonstrate that we may encounter these theoretical limitations in realistic settings with **extremely simple queries**」。
- LIMIT データセット: **1,000クエリ・各クエリに関連文書2件・全コーパス50,000文書**。「small」版は **46文書**。

| モデル | LIMIT full R@2 | R@10 | R@100 |
|---|---|---|---|
| **BM25** | **97.8** | **100.0** | **100.0** |
| GTE-ModernColBERT（multi-vector） | 83.5 | 97.6 | 99.1 |
| Gemini Embedding | 33.7 | 72.4 | 87.9 |
| Qwen3 Embedding | 19.0 | 52.3 | 73.8 |

- **本プロジェクトにとって最も重要かつ直感に反する結果**: **小さいコーパスは単一ベクトル密検索を救わない。むしろ悪化する。** LIMIT small（46文書）では Qwen3 Embedding の Recall@10 が **1.8%**（50,000文書版では 52.3%）まで落ち、**BM25 は 90.4% を維持する**。制約は索引規模ではなく**組み合わせ論的なもの**（どの top-k 部分集合が表現可能か）だからである。
  - → **「うちのコーパスは14編・104万字と小さいから密で十分だろう」という推論は、この論文によれば正確に逆である。**
- 著者の処方（verbatim）: 「The community should be aware of these limitations, both when creating evals and also by using alternate architectures—such as **cross-encoders / multi-vector / more expressive similarity functions**—when trying to handle the full range of instruction queries.」cross-encoder は LIMIT small を 「100% accuracy」 で解く。
- **正直に書くべき留保**: この論文が推奨しているのは **cross-encoder と multi-vector** であって、疎／密ハイブリッドではない。本文は 「sparse and dense hybrid solutions remain unexplored territory requiring future work」 と述べている。すなわち **LIMIT はハイブリッドの validation ではなく、「単一ベクトル密だけでは足りない」ことの validation である。** 本プロジェクトが持つ3段構成のうち、この論文が直接裏付けるのは **cross-encoder 再ランク**の層。
- **反論**: **査読論文・arXiv いずれでも形式的な反論は見つからなかった。** 非形式的な批判（多項式フィットの2桁外挿の信頼性、文書とクエリに構造的関係がない設定の人為性）はブログ等に存在する。2026-10-08 時点で「文献上は未反論」と書くのが正確。

**A2. BRIGHT** — arXiv 2407.12883、2024-07-16、**ICLR 2025**、xlang-ai。※**[数値はスニペットのみ・未確認]**
- 1,384件の推論集約的クエリ（経済学・心理学・数学・コーディング）。**MTEB 1位の SFR-Embedding-Mistral（MTEB 59.0 nDCG@10）が BRIGHT では 18.3 nDCG@10**。BM25 が 「a strong baseline」 で、「many subsequent works use BM25 as a first-stage retriever on which more sophisticated reranking models operate」。明示的なクエリ推論の付与で検索が 「up to 12.2 points」 改善。

**A3. BM25 Wins at Scale: A Scaling Study of Retrieval-Augmented Generation Paradigms** — arXiv 2607.26497、**v1 2026-07-29 / v3 2026-07-31**
- **28段の厳密な入れ子**のコーパス規模（約**450倍**の幅）で、質問と文書を固定して精度・トークン・レイテンシを追跡。語彙／密／グラフ索引／エージェント検索を比較。
- 結果: 最大規模で BM25 が他方式に対し約 **20ポイント**の精度差。**クロスオーバーは約1,000万コーパストークン**。File-System Agent は 「consumed **39 times** more query tokens at the bedrock」。企業の質問は 「contain precise lexical anchors while traps are semantically similar but factually wrong, so exact matching is therefore advantaged」。
- 結論 verbatim: 「Corpus growth increasingly favors global candidate ranking: **lexical retrieval is the strongest scalable default, while agentic reasoning works best after ranked discovery rather than in place of it.**」
- ⚠️ **本プロジェクトへの適用に関する正直な留保**: **クロスオーバーが約1,000万トークンであり、104万字の日本語コーパスはそれより1桁小さい。** したがってこの論文は、**本プロジェクトの規模では語彙チャネルの優位を支持していない。** ただし「語彙アンカーがある質問 vs 意味的に似て事実が違う罠」という機構は規模に依存せず、本コーパス（似た地名・似た数値が多い）には当てはまる。また「エージェント推論はランク付き検索の*代わり*ではなく*後*に効く」という結論は、本プロジェクトの「インデックス検索＋tool-calling ループ」という構成を支持する。

**A4. From BM25 to Corrective RAG** — arXiv 2604.01733、**2026-04-02**
- 「We benchmark **ten retrieval strategies** spanning sparse, dense, hybrid fusion, cross-encoder reranking, query expansion, index augmentation, and adaptive retrieval on a challenging financial QA benchmark of **23,088 queries over 7,318 documents** with mixed text-and-table content.」
- 最良構成: **2段ハイブリッド検索＋ニューラル再ランク、Recall@5 = 0.816、MRR@3 = 0.605。**
- 結論 verbatim: 「**BM25 outperforms state-of-the-art dense retrieval on financial documents, challenging the common assumption that semantic search universally dominates.**」※[スニペットのみ] BM25 は Recall@20 を除く全指標で text-embedding-3-large を上回り、理由は 「precise, domain-specific terminology」。
- **含意**: 7,318文書は**閉じたドメイン固有コーパス**で、BEIR より本プロジェクトに性格が近い。そして勝った構成は**まさにハイブリッド融合＋再ランク**。本プロジェクトの Recall@5=0.95 はこの論文の最良 0.816 より高く、より狭く整ったコーパスであることと整合する。

**A5. Latent Terms: Dense Retrievers Contain Trivially Extractable BM25-ready Zipfian Vocabularies** — arXiv 2605.29384、**2026-05-28**、Clavié・Lee・Shakir・Kato（JaColBERT／mxbai の著者＋加藤誠）
- 要旨 verbatim: 「models trained for dense retrieval, whether single- or multi-vector, learn representations that can trivially be decomposed into retrieval-ready sparse features. When trained on frozen retrievers, Sparse Autoencoders without any retrieval-specific adjustments extract a latent vocabulary with approximately Zipfian collection statistics, **directly suitable for classical sparse retrieval scoring via BM25**… Latent Terms is able to match or outperform single-vector scoring methods from its own base model as well as comparable SPLADE variants. In addition, **it substantially outperforms its base model on LIMIT**… neural retrievers contain more expressive and indexable structure than their default scoring functions expose.」
- **含意（2026年で最も知的に面白い結果）**: 同時に2つのことを示している。(a) 語彙側の援護 —「密モデルから抽出した語彙に BM25 式スコアリングをかけると、その密モデル自身の cosine スコアリングを上回る。LIMIT でも大幅に上回る」。(b) 将来の統合 —「別立ての語彙インデックスは、いずれ密モデル自身の SAE 分解で置き換えられうる」。まだ production ready ではなく日本語の結果もないが、著者に日本語 IR 研究者（加藤誠）が入っており注視に値する。

**A6. ベンダーの合意**: Google Vector Search（2026-10-07）、Azure AI Search（2026-08-31）、Elastic、Qdrant、Pinecone、MongoDB（2026-07-02）、Weaviate、Cohere の統合ガイド — **いずれも2025〜2026年時点でハイブリッドを推奨既定として文書化している。本調査で、ハイブリッド検索を廃止した／一般的な検索に密のみを推奨したベンダー文書はゼロだった。** 「密のみ」に最も近いのは Google 自身の File Search 製品と Cohere の意味検索チュートリアルである。

#### 側B: 「密（＋長文脈／エージェント検索）で十分」

**B1. Keyword search is all you need: Achieving RAG-Level Performance without vector databases using agentic tool use** — arXiv 2602.23368、**2025-12-19 提出、AAAI 2026**、Subramanian 他（**Amazon**）
- ⚠️ **この論文は通常の対立軸のどちらにも属さない。攻撃対象は*ベクトルDB*であって*語彙チャネル*ではない。**
- 要旨 verbatim: 「We question how much additional value **vector databases and semantic search** bring to RAG over simple, agentic keyword search in documents for question-answering… tool-based keyword search implementations within an agentic framework can attain **over 90% of the performance metrics** compared to traditional RAG systems **without using a standing vector database**.」
- ※[スニペットのみ・未確認] 6データセット（FinanceBench, BlockchainSolana, Llama2Paper, HistoryOfAlexnet ほか）、道具は `pdfmetadata.sh` / `rga` / `pdfgrep` を ReAct ループで。RAG 比で faithfulness 94.5%・context recall 88.0%・answer correctness 91.5%。FinanceBench では agentic keyword が RAG を answer correctness で6ポイント上回る（**30.40% 対 24.24%**）。**引用前に要確認。**
- **含意**: **2026年の最強の「埋め込みは要らない」論文は、「grep で足る」という主張である。** これは「密で足る」の正反対であり、**語彙チャネルの力の証拠**であって、同時にベクトルDBへの反証でもある。14編・104万字という規模ではエージェント grep ループは現実的に動くので、**安価な ablation ベースラインとして価値がある**（なお本プロジェクトは既に語彙オンリー方向を実測して効果ゼロを確認している）。

**B2. 実務家の「RAG は死んだ／エージェント検索がベクトルDBを置き換える」言説** — 2026年、ブログおよびベンダー周辺の論評。**一次情報でも査読済みでもない。[スニペットのみ]**
- 主張: コーディングエージェント（Claude Code, Cursor, Windsurf, Cline, Sourcegraph Amp）はベクトルDBに索引せず、検索をツールとして露出し just-in-time でロードする。
- **ただし同じ言説内に反証もある**: 「when the model has enough resources, long context beats RAG on average quality, but RAG is still much cheaper in tokens」「there is no silver bullet—the choice between RAG and long context depends on the model, the context size, the task type, and the retrieval characteristics」。
- **含意**: **この陣営が埋め込みの代替として挙げるものも grep／キーワードであって、より良い埋め込みではない。「密のみで足り、語彙は落としてよい」と論じる信頼できる2025〜2026年の情報源は本調査では見つからなかった。**

**B3. 暗黙の投票としての「密のみ」製品判断**: Google File Search（2026-10-01）は密のみでキーワード検索に言及しない。Voyage と Cohere の埋め込みマーケティング（2026-01-15 ほか）は密対密で語彙を論じない。**これが側B の最強の証拠である — 議論ではなく、語彙チャネルなしで出荷されているマネージド製品群という事実。**

#### 小さく閉じた日本語コーパスにとって、これが何を意味するか
1. **コーパスが小さいことは、期待する方向にハイブリッドの計算を変えない。** LIMIT の small 表では、単一ベクトル密モデルは46文書で50,000文書より*悪い*（Gemini Embedding R@2 1.6% 対 33.7%）のに BM25 は 85.7% を保つ。制約は表現論的で規模依存ではない。
2. **固有名詞・地名は、2026年の2つの別々のベンダー文書が名指しした密検索の失敗モードである。** Google（2026-10-07）「arbitrary product numbers, new brand names, or proprietary codenames」。Azure（2026-08-31）「product codes, highly specialized jargon, dates, and people's names」。鳥海地域の地名・在来種名・ローカル用語のコーパスはこの領域の真ん中にある。
3. **日本語における語彙チャネルの*ランキング*寄与は控えめ**（MIRACL-ja で密 72.8→密+疎 73.9 の +1.1、3チャネルで +2.4；JaColBERTv2.5 表の日本語5データセット平均で 0.694→0.714 の +2.0）。**その*再現率保険*としての寄与は完全一致型クエリに限って大きく現れる。** recall@5=0.95 の水準では、語彙チャネルは「他では取れない少数のクエリ」を救っている可能性が高く、**外す前にどのクエリかを特定すべき**である。
4. **kuromoji 形態素解析器を使った BM25 は、複数の JMTEB タスクで text-embedding-3-large を正面から上回る**（Jaqket 0.7829 対 0.6065、AbsArticle 0.9942 対 0.9238、MultiLongDoc 0.5991 対 0.3791）。本プロジェクトの語彙チャネルが bge-m3 lexical weights である（kuromoji BM25 ではない）ことを踏まえると、**kuromoji BM25 を第3のチャネルとして足す実験は安価で、3方向 RRF が最も「安定」だったという結果もある**。
5. **本調査では、小さく閉じた日本語コーパスにおける語彙チャネルの限界価値を直接測った研究は見つからなかった。** 上記はすべて開放ドメインの日本語ベンチ（JMTEB/MIRACL-ja/JQaRA）と、閉じた英語コーパスの研究からの推論である。**正直な推奨は、自前の評価セットでの ablation** であり、HAKARI-Bench と既存の recall@5 ハーネスがあれば1日で済む。

---

## 3. 本プロジェクトの現構成への評価

### 3.1 照合表 — 2026年の一次情報に対する現構成の位置

| 設計要素 | 現構成 | 2026年の一次情報が言っていること | 判定 |
|---|---|---|---|
| 密ベクトル検索 | `ruri-v3-310m`（JMTEB Retrieval 81.89） | 両社の中核。Anthropic は自社で埋め込みを作らず Voyage を推奨。OpenAI の埋め込みは**2024年1月の v3 から未更新**で、`text-embedding-3-large` は JMTEB Retrieval で ruri-v3-310m に **7.41ポイント劣る** | **妥当。日本語では公式推奨モデルより強い** |
| 語彙／疎チャネル | `bge-m3` lexical weights（学習済みスパース） | Anthropic: Tool Search Tool のサーバ既定が **regex と BM25**（埋め込みは custom 扱い）。OpenAI: マネージド `file_search` が 「**sparse keyword matches**」 を RRF 融合。2026-06 の Anthropic Cookbook が「埋め込みがぼかす固有名・ID・コードを捕まえる」と明言 | **妥当。両社のマネージド実装と同型** |
| 融合 | RRF | Anthropic Academy・Cookbook（`$rankFusion`）・OpenAI（`rrf_embedding_weight` / `rrf_text_weight`）がすべて RRF。理由は「cosine と BM25 はスケールが違い直接合算できない」「resilience to mismatched score scales」（Elastic） | **妥当** |
| 再ランク | `bge-reranker-v2-m3`（top-20、+0.7秒） | OpenAI は `ranker: "none"` で**明示的に切る**設計（＝既定オン）。Voyage `rerank-3`（2026-09-30）に「Recommended for most applications」。Pinecone は「**8% better than score fusion**」。LIMIT（ICLR 2026）が cross-encoder を処方として名指し | **層としては妥当。ただしモデルは差し替えるべき（§4.1）** |
| チャンク | `###`単位→800字再分割＋見出しパンくず前置（1,419チャンク、平均629字） | OpenAI の既定は **800トークン／オーバーラップ400**（本プロジェクトと同オーダー）。パンくず前置は `voyage-context-4`（2026-06-29）の「contextualized chunk embeddings … **without manual metadata augmentation**」と同じ発想の手動版。OpenAI GPT-5.2 ガイドは「**anchor claims to sections**」を推奨 | **妥当。考え方は2026年の製品化方向と一致** |
| ツール数 | 2（`search_knowledge` / `grep_knowledge`） | Anthropic: 「curating a minimal viable set of tools」、Tool Search Tool は「10個未満なら不要」。**OpenAI Deep Research は自前コーパスへのエージェント検索を `search` + `fetch` の2ツールに固定し、それ以外のインタフェースを非対応と明記** | **妥当。OpenAI の公式抽象と同じ粒度** |
| agentic ループ | LangGraph tool-calling | Anthropic Research は「multiple searches that build on each other」。「Simple fact-finding requires just 1 agent with **3-10 tool calls**」。OpenAI は「**Do not ever rely on a single query**」 | **妥当** |
| RAG か長文脈か | 104万字 ≒ 70〜100万トークン相当 | Anthropic: 「knowledge base smaller than **200,000 tokens**… you can just include the entire knowledge base in the prompt」。本コーパスは1桁超過 | **RAG が必要。判断は正しい** |
| オフライン・ローカル | vLLM + Qwen3-30B-A3B、全モデル Apache-2.0/MIT でローカル | 両社の推奨モデル（Voyage, OpenAI embeddings）はいずれも API 専用。ローカル要件を保つなら自前構成が唯一の道 | **妥当。制約と整合** |

### 3.2 「語彙検索は古いのか」への直接回答

**古くない。そして「古い」という主張を支持する信頼できる2025〜2026年の情報源は、本調査では1つも見つからなかった。**

最も強い証拠は2つ。
1. **Anthropic が2025年11月に新規設計し2026年10月時点で現役の Tool Search Tool は、サーバ側の既定実装として regex と BM25 の2種しか提供していない**（埋め込みはクライアント側 custom 実装）。「BM25 は古い技術」が正しければ、2025年末の新規 API が BM25 を既定に選ぶことはない。
2. **OpenAI のマネージド `file_search` は、API スキーマ上で「semantic embedding matches versus sparse keyword matches」の RRF バランスを `embedding_weight` / `text_weight` として露出している。** 疎キーワード検索は現役の出荷機能である。

本コーパスに固有の事情として、**2026年のベンダー文書2つが、密検索が失敗する領域を名指しで列挙しており、それが本コーパスの性質に正確に一致する**。
- Google（Vertex AI Vector Search、**2026-10-07 最終更新**）: 失敗するのは 「arbitrary product numbers, new brand names, or **proprietary codenames**」— 埋め込みモデルが学習時に見ていない語。適用判断は 「Implement hybrid search when your data includes **keywords, codes, or domain-specific terms outside typical embedding model training**」。
- Microsoft Azure AI Search（**2026-08-31**）: 「Some scenarios, such as querying over **product codes, highly specialized jargon, dates, and people's names**, perform better with keyword search because it can identify exact matches.」

鳥海国定公園のコーパス（地名・滝名・湧水名・登山口名・在来種名・標高・開通日）は、この「埋め込みの学習分布外の固有名詞と数値」の領域の真ん中にある。

**さらに、本プロジェクトが持っていた「コーパスが小さいから密で十分だろう」という直感は、理論的に逆であると判明した。**
- **On the Theoretical Limitations of Embedding-Based Retrieval**（arXiv 2508.21038、v1 2025-08-28 / v2 2026-03-12、**ICLR 2026 採択**、Google DeepMind + JHU）は、「返しうる top-k 部分集合の数が埋め込み次元で上限づけられる」ことを示し、LIMIT データセットで検証した。
- **LIMIT small（46文書）では、単一ベクトル密モデルは50,000文書版より*悪化する*。** Qwen3 Embedding の Recall@10 は 52.3%（50k）→ **1.8%（46文書）**。Gemini Embedding の Recall@2 は 33.7% → **1.6%**。一方 **BM25 は Recall@10 90.4% を維持**する。
- 制約は索引規模ではなく**組み合わせ論的**（どの top-k 部分集合が表現可能か）だからである。
- ⚠️ **正直な留保**: この論文が処方として名指しているのは **cross-encoder と multi-vector** であって疎／密ハイブリッドではない。本文は「sparse and dense hybrid solutions remain unexplored territory requiring future work」と述べている。すなわち **LIMIT はハイブリッドの validation ではなく「単一ベクトル密だけでは足りない」ことの validation である。** 本プロジェクトの3段構成のうち、この論文が直接裏付けるのは**第3段の cross-encoder 再ランク**。
- **反論は、査読論文・arXiv いずれにも見つからなかった**（2026-10-08 時点で文献上は未反論。非形式的な批判はブログ等に存在する）。

**公平に書くべき留保が2つある。**
1. **語彙チャネルの寄与量はコーパス依存で、小さいこともある。** Anthropic 自身の Cookbook 実測（9コードベース・248クエリ）では、Contextual Embeddings の上への BM25 追加は Pass@5 **+0.74pt**、Pass@10 では **−0.03pt（わずかに悪化）**。日本語の開放ドメインでも控えめで、bge-m3 論文の MIRACL-ja では密 72.8 → 密+疎 73.9 の **+1.1 nDCG@10**（3チャネル全部で +2.4）、JaColBERTv2.5 の日本語5データセット平均で 0.694 → 0.714 の **+2.0**。
   - 一方、**本プロジェクトの自前実測は recall@4k字 +7.5pt（0.825→0.900）で1桁大きい。** この差こそが「閉じた・固有名詞中心・日本語」という条件の効果であり、**開放ドメインのベンチ数値を根拠に判断してはいけない**ことを示している。**自前実測を判断根拠にしている現在のやり方が正しい。**
2. **「語彙併用を推奨する」と明示した2025〜2026年の*新規*記事は、両社ともに存在しない。** 2026年の証拠は「記事の推奨」ではなく「製品の既定実装」と「Cookbook／Academy の現役教材」である。この区別は報告の際に崩してはいけない。

### 3.3 時代遅れな点

**検索アーキテクチャそれ自体に時代遅れな点は見つからなかった。密＋学習済みスパース＋RRF＋再ランク＋2ツールの agentic ループという構成は、2026年の指針に照らして妥当であり、構成の変更は不要である。**

ただし、**個別のモデル選択に1点、検索の周辺（戻り値・評価・プロンプト）に3点の差分がある。** いずれも検索方式の変更ではない。

1. **【モデル】現行の再ランカー `BAAI/bge-reranker-v2-m3` は、日本語では2026年時点の最良から大きく劣る。** 独立した2つの2025年評価が一致している（§D-2）。`cl-nagoya/ruri-v3-reranker-310m` との差は **JQaRA nDCG@10 で +19.6ポイント（67.3 → 86.9）**、しかもパラメータは **568M → 315M と小さい**。→ §4.1
2. **【戻り値】残存失敗 F02（表が兄弟チャンクに分断され5位圏外）は検索方式の問題ではなく戻り値設計の問題。** `02R` §5 自身が Parent Document Retrieval を処方として挙げている。公式側の方向と一致（`voyage-context-4` の「チャンク単位のベクトルに文書全体の文脈を持たせる」、Anthropic「return only high signal information」、OpenAI「anchor claims to sections」）。→ §4.2
3. **【評価】検索単体（recall@5）に寄っており、agentic ループ全体の指標が弱い。** Anthropic『Demystifying evals for AI agents』（**2026-01-09**）は outcome と transcript（`n_turns` / `n_toolcalls` / `n_total_tokens`）を分け、groundedness / coverage / source quality を**別々の LLM-judge** で採点し、非決定性に **pass^k** を使えとしている。44問という規模は公式推奨（20〜50）内で適切。→ §4.3
4. **【プロンプト】残存失敗 C01（正本選択ミス）に対する2026年の処方は、検索器ではなくプロンプトである。** OpenAI の ChatGPT Enterprise Prompting Guide（**2026-04-27**）が「Source ranking rules」「Conflict handling」を明文で書く手法を示している。また検索の呼び方の指針（「start with short, broad queries」「many small and targeted searches」「Do not ever rely on a single query」「3-10 tool calls」）がまだ取り込めていない。→ §4.4

### 3.4 採用すべきでないもの（本調査で明確に否定できたもの）

- **grep／エイリアス辞書による語彙オンリー構成への置き換え**: 本プロジェクトで効果ゼロを既に実測済み（`02R` §4、`09_gazetteer_survey.md`）。Claude Code が grep だけで足りるのは**クエリが識別子そのもので一致するコード検索の性質**に依存しており、自然言語の言い換えが支配的な観光Q&Aには転用できない。なお Anthropic 公式ドキュメントは Claude Code について vector search を否定していない（言及自体がない）。
- **Tool Search Tool 相当の導入**: Anthropic が「10個未満なら不要」、OpenAI が「namespace ごとに10関数未満に抑えよ」と明記。現在2ツール。
- **知識グラフへの置き換え**: Anthropic 公式レシピ（**2026-03-23**）の実測が Precision 1.00 / **Recall 0.38〜0.55** と低再現。動機も「複数文書にまたがる多ホップ質問」に限定され（「RAG retrieval won't chain the facts for you」）、本プロジェクトの主要な失敗モードではない。
- **全コーパスの長文脈投入**: 104万字は Anthropic の「200kトークン未満なら全部入れろ」閾値を1桁超過。
- **LLM 生成版 Contextual Retrieval**: 既に `02R` §6.7 で実測し、見出しパンくず（コストゼロ）を上回らないと確認済み。
- **OpenAI / Voyage の API 埋め込みへの乗り換え**: `text-embedding-3-large` は JMTEB Retrieval で ruri-v3-310m に 7.41ポイント劣り、かつ2024年1月から未更新。`voyage-context-4` は魅力的だが **API 専用**でローカル完結の前提を崩す。
- **BM25 Wins at Scale（arXiv 2607.26497、2026-07-29）を根拠にした判断**: この論文のクロスオーバーは**約1,000万コーパストークン**で、本コーパスはそれより1桁小さい。**本プロジェクトの規模では語彙チャネルの優位を支持していない。** 引用する際はこの条件を必ず添える。

---

## 4. 採用を検討すべき新しい手法

優先度順。各項目に「根拠」「実装」「測り方」「予想コスト」「採否の判断基準」を付す。評価は既存の44問セット（`eval/retrieval_eval_set.jsonl`）と `spike/run_eval.py` を再利用できる。

### 4.1 【最優先・ほぼ確実に得】再ランカーを `ruri-v3-reranker-310m` に差し替える

- **根拠**: 独立した2つの2025年評価が一致。モデルカード（https://huggingface.co/cl-nagoya/ruri-v3-reranker-310m 、本調査で直接確認）と第三者 hotchpotch の評価（https://secon.dev/entry/2025/05/08/100000-japanese-reranker-v2/ 、**2025-05-08**）。

| | 現行 `bge-reranker-v2-m3` | `ruri-v3-reranker-310m` | 差 |
|---|---|---|---|
| JQaRA nDCG@10 | 67.3 | **86.9** | **+19.6** |
| JaCWIR MAP@10 | 93.4 | **95.4** | +2.0 |
| MIRACL Recall@30 | 94.9 | **97.3** | +2.4 |
| パラメータ（埋め込み除く） | 568M (303M) | **315M (236M)** | **−253M** |
| 4ベンチ平均（hotchpotch 評価） | 0.8512 | **0.9171** | +0.0659 |

- **差し替えが容易な理由**: 最大系列長 8192、**Apache-2.0**、ベースは `cl-nagoya/ruri-v3-pt-310m`（ModernBERT-Ja）で**現行の密モデル `ruri-v3-310m` と同系**。`sentence-transformers` の `CrossEncoder("cl-nagoya/ruri-v3-reranker-310m")` で使え、**プレフィックス不要**。
- **実装**: 1行の差し替え。再ランクは既に着脱可能に実装済み（`02R` §1）。
- **測り方**: 44問で recall@1 / @3 / @5、MRR@10、recall@4k字、正解到達中央値、再ランク時間（現行 0.76秒/クエリ）を再測。残存失敗 C01・F02 の挙動も確認。
- **予想コスト**: 実装30分。パラメータが小さいので**レイテンシは下がる可能性が高い**（現行 +0.7秒 → 短縮見込み）。VRAM も減る。
- **採否基準**: recall@5 が 0.95 を下回らず、かつ recall@1（現行 0.55）または MRR@10（現行 0.713）が改善すれば採用。**recall@5 は既に 0.95 で天井に近いので、見るべきは recall@1 と MRR**。

### 4.2 【次善】Parent Document Retrieval を `search_knowledge` の戻り値に入れる

- **根拠**: `02R` §5 の自前処方（F02・C01 の両方を救えると分析済み）。公式側の裏付けは `voyage-context-4`（**2026-06-29**）の「チャンク単位のベクトルに文書全体の文脈を持たせる」方向、Anthropic「Tool implementations should take care to return only high signal information」「`read_logs` ではなく `search_logs`（関連行＋前後文脈）」、OpenAI GPT-5.2 ガイドの「**anchor claims to sections**（『In the "Data Retention" section…』のようにセクション名に紐づけて述べさせる）」。
- **実装**: インデックスは C4 のまま。戻り値に「所属 `###` セクションの全文（上限付き、例 2,000字）」とそのセクション名を含める。
- **測り方**: F02 を含む44問で recall@5 と正解到達中央値（現行 1,009字）を再測。加えて**戻り値の平均トークン数**を記録（公式指針は Claude Code で25,000トークン上限）。
- **予想コスト**: 実装半日。検索レイテンシ増はほぼゼロ（ディスク読みのみ）。トークンは1検索あたり概ね2〜3倍（平均629字 → 最大2,000字）。
- **採否基準**: F02 が解け、かつ戻り値トークンが現行の3倍以内なら採用。

### 4.3 agentic ループの評価を Anthropic の2026年方式に合わせる

- **根拠**: Anthropic『Demystifying evals for AI agents』（**2026-01-09**）。「20-50 simple tasks drawn from real failures is a great start.」「Combine grader types. **Groundedness** checks verify that claims are supported by retrieved sources, **coverage** checks define key facts a good answer must include, and **source quality** checks confirm the consulted sources are authoritative, rather than simply the first retrieved」「grade each dimension with an **isolated** LLM-as-judge rather than using one to grade all dimensions」「give the LLM a way out, like providing an instruction to return 'Unknown'」。非決定性には **pass@k と pass^k**。
- **実装**: (a) transcript 指標（`n_turns` / `n_toolcalls` / `n_total_tokens`）をログに追加、(b) groundedness・coverage・source quality を**独立した3つの LLM-judge** で採点（各 judge に「情報不足なら Unknown」を入れる）、(c) 同一問を k=5 回流して **pass@5 と pass^5** を出す。
- **測り方**: それ自体が測定基盤。現行44問にそのまま適用。
- **予想コスト**: 実装1〜2日。ローカル vLLM なので judge の推論費は電力のみ。pass^5 は実行時間が5倍。
- **採否基準**: **導入そのものを推奨。** これがないと §4.1・§4.2・§4.4 の良否が「recall@5 = 0.95 の天井」に隠れて判定できない。**特に source quality（正本かどうか）は C01 型の失敗を測る唯一の指標である。**

### 4.4 検索プロンプトと正本ランキング方針の明文化（最小コスト・即実装可）

- **根拠（検索の呼び方）**: 「start with short, broad queries, evaluate what's available, then progressively narrow focus」（Anthropic、**2025-06-13**）／「many small and targeted searches instead of a single, broad search」（Anthropic、**2025-09-11**）／「Simple fact-finding requires just 1 agent with **3-10 tool calls**」（同、2025-06-13）／「**Do not ever rely on a single query.**」「Keep iterating until additional searching is unlikely to materially change the answer」（OpenAI GPT-5.2、**2025-12-11**）／ツール記述は「**1–2 sentences** for what they do and when to use them」（同）。
- **根拠（正本ランキング＝C01 対策）**: OpenAI ChatGPT Enterprise Prompting Guide（**2026-04-27**）。「Your job is to find the **most authoritative and up-to-date** internal answer, **reconcile conflicts across documents**」／「## Source ranking rules Prioritize in this order: 1) …(source of truth) 2) … 3) …」／「## Conflict handling If two docs disagree: **Prefer … the doc that explicitly says it is the source of truth**; **Call out the discrepancy** and recommend which doc should be treated as current.」
- **実装**: システムプロンプトとツール description の文面変更のみ。具体的には (a) 14編のうちどれが何の正本かを明記した「Source ranking rules」節を追加（例: 面積・指定年月日の正本は01編、年間カレンダーは09編）、(b) 矛盾時の扱い（正本を優先し、食い違いを明示して述べる）、(c) 「短く広く始めて絞る」「単一クエリに頼らない」「通常3〜10回のツール呼び出し」、(d) `search_knowledge` の戻り値にトークン上限と truncation の既定値を明示。
- **測り方**: §4.3 の transcript 指標で `n_toolcalls` の分布を見る。C01 型は source quality judge で測る。
- **予想コスト**: 半日。追加トークンは数百で無視できる。
- **採否基準**: 回答品質が落ちずに `n_toolcalls` が 3〜10 の帯に収まり、source quality スコアが改善すれば採用。公式の見立ては「Even small refinements to tool descriptions can yield dramatic improvements」。
- ⚠️ **ただし注意**: OpenAI は逆方向の失敗も報告している。「Be THOROUGH when gathering information. Make sure you have the FULL picture before replying.」というプロンプトは Cursor で **「counterproductive… caused the model to overuse tools by calling search repetitively」** だった。**徹底を命じるのではなく、停止条件を与えるのが正しい形。**

### 4.5 14編の目次を常駐させた編ルーティング（progressive disclosure）

- **根拠**: Anthropic Agent Skills（**2025-10-16**）の3段 progressive disclosure。「At startup, the agent pre-loads the `name` and `description` of every installed skill into its system prompt.」「If certain contexts are mutually exclusive or rarely used together, keeping the paths separate will reduce the token usage.」／OpenAI『Rethinking skills and prompts for GPT-6 Astra』「**make the root document a minimal router that points to supporting docs and scripts**」「Prompting the model to read files before every edit is a great way to burn context」。
- **実装**: 14編のタイトル＋1行説明（計 数百トークン）をシステムプロンプトに常駐させ、`search_knowledge` に編フィルタ引数を追加。§4.4 の Source ranking rules と同じ場所に置けるので併せて実装するのが効率的。
- **測り方**: C01 型の正本選択ミスが改善するかを44問＋ source quality judge で測る。
- **予想コスト**: 1日。常駐トークンは数百で無視できる。
- **採否基準**: C01 型が減れば採用。減らなければ常駐トークン分だけ損なので不採用。

### 4.6 RRF の重みを評価セットでチューニングする（安価な実験）

- **根拠**: Qdrant 公式ドキュメントの明示的な判断規則 — **評価セットがあるなら「Weighted RRF, with weights tuned on a train/val split」**、ない場合の安全な既定が素の RRF。MongoDB は 「weighing lexical and vector queries on a **per-query basis** rather than having static weights for all queries」 を推奨。Anthropic Cookbook の例は `semantic 0.8 / bm25 0.2`、OpenAI も `embedding_weight` / `text_weight` を露出（ただし**両社とも推奨値は公開していない**）。
- **実装**: 44問を train/val に分け（例: 30/14）、密:疎の重みを格子探索。既存の RRF 実装にパラメータを足すだけ。
- **測り方**: val 側の recall@1 / MRR@10 / recall@4k字。train で選んだ重みが val で崩れないか必ず確認する（44問は小さいので過学習しやすい）。
- **予想コスト**: 半日。推論コストはインデックス再構築不要なので無視できる。
- **採否基準**: val で recall@1 または MRR が改善し、かつ均等重みに対して劣化するクエリ型が出ないこと。**44問という規模では過学習のリスクが実質的なので、改善幅が小さければ均等重みを維持するのが正しい。**

### 4.7 kuromoji BM25 を第3チャネルとして足す（効果が読みにくいので検証扱い）

- **根拠**: 日本語 JMTEB 11タスクの3方向比較（https://zenn.dev/taimo/articles/28a1d0eccbc199 、**2026-04-19**。※ベンダーでも査読論文でもない**個人ブログ**の実験）。**kuromoji 形態素解析器による BM25 は Jaqket（0.7829 対 密 0.6065）・AbsArticle（0.9942 対 0.9238）・MultiLongDoc（0.5991 対 0.3791）で `text-embedding-3-large` を正面から上回る。** 3方向 RRF は「どのタスクでも最悪4位」という**安定性**で最良。
- **ただし同じ記事の結論が逆向きの示唆を含む**: 「sacrifices peak performance for consistency」であり、「**domain-fixed scenarios benefit from single-method selection**」。**本プロジェクトはまさにドメイン固定**である。
- **実装**: kuromoji/Sudachi トークナイザ + BM25 を3本目の枝として RRF に追加。
- **測り方**: 44問で recall@1 / @5 / recall@4k字。**加えてクエリ型別（`02R` の型分類）に分解して、どの型が改善しどの型が劣化するかを見る。**
- **予想コスト**: 1日（トークナイザ導入含む）。検索時間は微増。
- **採否基準**: **全体平均ではなく「型別に劣化がないこと」を条件にする。** 既に学習済みスパース（bge-m3 lexical）が語彙の役割を担っており、bge-m3 論文は「sparse… outperforms the typical BM25 methods in all languages」と述べている。**素の BM25 の追加寄与は小さい可能性が高く、優先度は低い。**

### 4.8 検討はするが現時点では非推奨

- **`voyage-context-4` への置き換え**（Voyage blog **2026-06-29**、120kトークン文脈、`contextualized_embed()`）: 本プロジェクトのパンくず前置を学習で置き換える正当な候補だが **API 専用**で、ローカル完結という前提を崩す。
- **`voyage-4-nano`**（Apache-2.0 のオープンウェイト、2048次元既定、32,000トークン）: 自前実行可能だが、**日本語（JMTEB 等）での ruri-v3-310m との比較データを本調査では確認できなかった。** 採用前に自前44問での A/B が必須。
- **`ruri-v3-130m` への縮小**: JMTEB Retrieval は **310m と同じ 81.89**（310m の Avg 優位は STS / Classification / Clustering 由来）。検索だけが目的なら42%のパラメータで同スコアの可能性がある。レイテンシ／VRAM が問題になったときの選択肢。
- **JaColBERT / 後期相互作用の追加**: JaColBERTv2.5（arXiv 2407.20750、**2024-07-30**、JNLP Vol.32 No.1 2025 に学術誌版）が日本語の最良で、**v2.6 も v3 も存在しない**（明示的に検索して確認）。110Mパラメータで日本語5ベンチ平均 0.752。LIMIT では multi-vector が単一ベクトルを大きく上回る（GTE-ModernColBERT R@2 83.5% 対 Gemini Embedding 33.7%）ので理論的な魅力はあるが、**インデックスサイズと実装コストが大きく、recall@5 = 0.95 の現状で費用対効果が読めない。**
- **知識グラフ**: §3.4 の理由により非推奨。将来「複数編にまたがる多ホップ質問」が失敗の主因になった場合に再検討。
- **HAKARI-Bench による自前コーパス評価**（arXiv 2606.22778、**2026-06-22**、Yuichi Tateno）: BM25・密・疎・後期相互作用・リランカーの**5系統を同一条件で比較**でき、NanoJMTEB-v2（日本語）を含み MIT ライセンス。**本プロジェクトの問いに最も合った道具**だが、既存の44問ハーネスで同じ ablation が既にできているため、**新規採用の優先度は低い**。将来チャネル構成を本格的に見直すときの基盤として記録しておく。
  - ⚠️ この論文のマクロ nDCG@10（BM25 50.24 / 最良の密 64.93 / 疎 34.16 / 最良のリランカー 68.03）は、取得時の要約が分散した表から組み立てた値であり、**引用前に原文の再確認を要する**。

---

## 5. 参考文献一覧（公開日つき）

凡例: ✅ = WebFetch で実ページを開いて記述を確認済み。△ = ページは開いたが一部が本文に現れず不完全。⚠️ = スニペットのみ／二次情報で、断定には使っていない。

### A. Anthropic 公式

| # | 文献 | URL | 公開日／更新日 | 確認 |
|---|---|---|---|---|
| A1 | Introducing Contextual Retrieval | https://www.anthropic.com/engineering/contextual-retrieval | 2024-09-19 | ✅ |
| A2 | Enhancing RAG with contextual retrieval（Cookbook） | https://platform.claude.com/cookbook/capabilities-contextual-embeddings-guide | 2024-09-13 | ✅ |
| A3 | Building effective agents | https://www.anthropic.com/engineering/building-effective-agents | 2024-12-19 | ✅ |
| A4 | Claude takes research to new places | https://claude.com/blog/research | 2025-04-15 | ✅ |
| A5 | How we built our multi-agent research system | https://www.anthropic.com/engineering/multi-agent-research-system | 2025-06-13 | ✅ |
| A6 | Writing effective tools for agents — with agents | https://www.anthropic.com/engineering/writing-tools-for-agents | 2025-09-11 | ✅ |
| A7 | Effective context engineering for AI agents | https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents | 2025-09-29 | ✅ |
| A8 | Equipping agents for the real world with Agent Skills | https://www.anthropic.com/engineering/equipping-agents-for-the-real-world-with-agent-skills | 2025-10-16 | ✅ |
| A9 | Code execution with MCP: Building more efficient agents | https://www.anthropic.com/engineering/code-execution-with-mcp | 2025-11-04 | ✅ |
| A10 | Introducing advanced tool use on the Claude Developer Platform | https://www.anthropic.com/engineering/advanced-tool-use | 2025-11-24 | ✅ |
| A11 | Tool search with embeddings（Cookbook） | https://platform.claude.com/cookbook/tool-use-tool-search-with-embeddings | 2025-11-24 | ✅ |
| A12 | Effective harnesses for long-running agents | https://www.anthropic.com/engineering/effective-harnesses-for-long-running-agents | 2025-11-26 | ✅ |
| A13 | Demystifying evals for AI agents | https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents | 2026-01-09 | ✅ |
| A14 | Knowledge graph construction with Claude（Cookbook） | https://platform.claude.com/cookbook/capabilities-knowledge-graph-guide | 2026-03-23 | ✅ |
| A15 | Harness design for long-running application development | https://www.anthropic.com/engineering/harness-design-long-running-apps | 2026-03-24 | ✅ |
| A16 | Fraud Review Agent with MongoDB Atlas and Claude Managed Agents（Cookbook） | https://platform.claude.com/cookbook/managed-agents-cma-with-mongodb-atlas | 2026-06-22 | ✅ |
| A17 | Tool search tool（docs） | https://platform.claude.com/docs/en/agents-and-tools/tool-use/tool-search-tool | 継続更新・参照日 2026-10-08 | ✅ |
| A18 | Memory tool（docs） | https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool | 継続更新・参照日 2026-10-08 | ✅ |
| A19 | Embeddings（docs） | https://platform.claude.com/docs/en/build-with-claude/embeddings | 継続更新・参照日 2026-10-08 | ✅ |
| A20 | Search results（docs） | https://platform.claude.com/docs/en/build-with-claude/search-results | 継続更新・参照日 2026-10-08 | ✅ |
| A21 | Claude Code: Tools reference | https://code.claude.com/docs/en/tools-reference | 継続更新・参照日 2026-10-08 | ✅ |
| A22 | Claude Code: How Claude Code works | https://code.claude.com/docs/en/how-claude-code-works | 継続更新・参照日 2026-10-08 | ✅ |
| A23 | Claude Code: Best practices | https://code.claude.com/docs/en/best-practices（旧 anthropic.com/engineering/claude-code-best-practices、2025-04-18） | 継続更新・参照日 2026-10-08 | ✅ |
| A24 | Claude Code: Code intelligence plugins | https://code.claude.com/docs/en/plugins/code-intelligence | 継続更新・参照日 2026-10-08 | ✅ |
| A25 | engineering 記事インデックス（全25本の目録） | https://www.anthropic.com/engineering | 参照日 2026-10-08 | ✅ |
| A26 | A Multi-index RAG pipeline（Anthropic Academy） | https://academy.claude.com/courses/claude-with-google-cloud-s-vertex-ai/a-multi-index-rag-pipeline | **日付表記なし** | ✅ |
| A27 | Retrieval augmented generation (RAG) for projects（support） | https://support.claude.com/en/articles/11473015-retrieval-augmented-generation-rag-for-projects | 「over a month ago」更新 | △ |
| A28 | anthropic-cookbook リポジトリ | https://github.com/anthropics/anthropic-cookbook | 参照日 2026-10-08 | △ |

### B. OpenAI 公式

※ `developers.openai.com` の guide / reference 群は**ページ内に公開日表記がない**（HTTP `last-modified` はサイトビルド時刻）。Cookbook の日付は `registry.yaml` の `date:` に由来。

| # | 文献 | URL | 公開日 | 確認 |
|---|---|---|---|---|
| B1 | Retrieval（ガイド） | https://developers.openai.com/api/docs/guides/retrieval | ページ上不可 | ✅ |
| B2 | File search（ツールガイド） | https://developers.openai.com/api/docs/guides/tools-file-search | ページ上不可 | ✅ |
| B3 | Create a model response（API リファレンス、`FileSearch` スキーマ） | https://developers.openai.com/api/reference/resources/responses/methods/create | ページ上不可 | ✅ |
| B4 | Search vector store（API リファレンス） | https://developers.openai.com/api/reference/resources/vector_stores/methods/search | ページ上不可 | ✅ |
| B5 | Vector embeddings（ガイド） | https://developers.openai.com/api/docs/guides/embeddings | ページ上不可 | ✅ |
| B6 | Models 索引 | https://developers.openai.com/api/docs/models | ページ上不可 | ✅ |
| B7 | Web search（ガイド） | https://developers.openai.com/api/docs/guides/tools-web-search | ページ上不可 | ✅ |
| B8 | Deep research（ガイド） | https://developers.openai.com/api/docs/guides/deep-research | ページ上不可（本文に 2026-07-23 停止告知） | ✅ |
| B9 | Tool search（ガイド） | https://developers.openai.com/api/docs/guides/tools-tool-search | ページ上不可 | ✅ |
| B10 | Compaction（ガイド） | https://developers.openai.com/api/docs/guides/compaction | ページ上不可 | ✅ |
| B11 | Working with evals（ガイド） | https://developers.openai.com/api/docs/guides/evals | ページ上不可（本文に 2026-10-31 read-only / 2026-11-30 停止告知） | ✅ |
| B12 | Assistants API migration | https://developers.openai.com/api/docs/assistants/migration | ページ上不可（本文に 2026-08-26 sunset） | ✅ |
| B13 | Rethinking skills and prompts for GPT-6 Astra（blog） | https://developers.openai.com/blog/rethinking-skills-and-prompts-for-gpt-6-astra | ページ上不可 | ✅ |
| B14 | GPT-5 prompting guide（Cookbook） | https://developers.openai.com/cookbook/examples/gpt-5/gpt-5_prompting_guide | 2025-08-07 | ✅ |
| B15 | GPT-5.1 Prompting Guide（Cookbook） | https://developers.openai.com/cookbook/examples/gpt-5/gpt-5-1_prompting_guide | 2025-11-13 | ✅ |
| B16 | GPT-5.2 Prompting Guide（Cookbook） | https://developers.openai.com/cookbook/examples/gpt-5/gpt-5-2_prompting_guide | 2025-12-11 | ✅ |
| B17 | Using file search tool in the Responses API（Cookbook） | https://cookbook.openai.com/examples/file_search_responses | 2025-03-11（最終コミット 2025-08-06） | ✅ |
| B18 | Multi-Tool Orchestration with RAG（Cookbook） | https://developers.openai.com/cookbook/examples/responses_api/responses_api_tool_orchestration | 2025-03-28 | ✅ |
| B19 | Temporal Agents with Knowledge Graphs（Cookbook） | https://developers.openai.com/cookbook/examples/partners/temporal_agents_with_knowledge_graphs/temporal_agents | 2025-07-22 | ✅ |
| B20 | ChatGPT Enterprise Prompting Guide（Cookbook） | https://developers.openai.com/cookbook/examples/chatgpt/chatgpt_prompt_guide/chatgpt_prompt_guide | 2026-04-27 | ✅ |
| B21 | Prior authorization review assistant（Cookbook、AWS パートナー執筆） | https://developers.openai.com/cookbook/examples/partners/aws/policy_to_review_prior_authorization_agents_sdk_agentcore | 2026-08-10 | ✅ |
| B22 | Deep research 発表の PDF スナップショット | https://cdn.openai.com/API/docs/deep_research_blog.pdf | フッタに February 2, 2025 | ✅ |
| B23 | `llms-full.txt`（API docs 全文、5.35MB / 865見出し）— 沈黙の検証に使用 | https://developers.openai.com/api/llms-full.txt | 参照日 2026-10-08 | ✅ |
| B24 | `llms-full.txt`（blog 全文、404KB / 30記事）— 同 | https://developers.openai.com/blog/llms-full.txt | 参照日 2026-10-08 | ✅ |
| — | `openai.com/index/*` / `help.openai.com/*`（`introducing-company-knowledge` 等） | — | — | **HTTP 403 で開けず。未確認。** |

### C. ベンダー公式ドキュメント

| # | 文献 | URL | 公開日／更新日 | 確認 |
|---|---|---|---|---|
| C1 | Google: About hybrid search (Vertex AI Vector Search) | https://docs.cloud.google.com/vertex-ai/docs/vector-search/about-hybrid-search | **2026-10-07 UTC 更新** | ✅ |
| C2 | Google: Gemini API Embeddings | https://ai.google.dev/gemini-api/docs/embeddings | 2026-09-17 UTC 更新 | ✅ |
| C3 | Google: Gemini API File search | https://ai.google.dev/gemini-api/docs/generate-content/file-search | 2026-10-01 UTC 更新 | ✅ |
| C4 | Microsoft: Hybrid search overview (Azure AI Search) | https://learn.microsoft.com/en-us/azure/search/hybrid-search-overview | **ms.date 2026-08-31 / updated 2026-09-01** | ✅ |
| C5 | Microsoft: Azure AI Search outperforming vector search with hybrid retrieval and reranking | https://techcommunity.microsoft.com/blog/azure-ai-foundry-blog/azure-ai-search-outperforming-vector-search-with-hybrid-retrieval-and-ranking-capabilities/3929167 | 2023-09-18（2023-11-24 更新） | ⚠️ 原ページが本文を返さず、表は第三者ミラー（argonsys.com）から。**2023年・Ada-002** |
| C6 | Microsoft: Hybrid search ranking (RRF) | https://learn.microsoft.com/en-us/azure/search/hybrid-search-ranking | 不明 | ⚠️ スニペットのみ |
| C7 | Voyage AI: Rerankers（docs） | https://docs.voyageai.com/docs/reranker | **2026-09-29 更新** | ✅ |
| C8 | Voyage AI: rerank-3 and rerank-3-lite | https://blog.voyageai.com/2026/09/30/rerank-3/ | 2026-09-30 | ✅（一部の数値の対応関係は要再確認） |
| C9 | Voyage AI: Voyage 4 model family | https://blog.voyageai.com/2026/01/15/voyage-4/ | 2026-01-15 | ✅（Gemini との差分は未解決） |
| C10 | Voyage AI: voyage-context-4 | https://blog.voyageai.com/2026/06/29/voyage-context-4/ | 2026-06-29 | △（A19 経由で存在と説明を確認） |
| C11 | MongoDB: How to Perform Hybrid Search (Atlas) | https://www.mongodb.com/docs/atlas/atlas-vector-search/hybrid-search/ | 日付不明 | ✅ |
| C12 | MongoDB: Improving Agent Retrieval with Native Reranking and Hybrid Search | https://www.mongodb.com/company/blog/product-release-announcements/improving-agent-retrieval-native-reranking-hybrid-search | **2026-07-02** | ✅ |
| C13 | Cohere: Rerank model overview | https://docs.cohere.com/docs/rerank | 日付なし | ✅ |
| C14 | Cohere: Best Practices for using Rerank | https://docs.cohere.com/docs/reranking-best-practices | 日付なし | ✅ |
| C15 | Cohere: Semantic Search with Cohere Models | https://docs.cohere.com/docs/semantic-search-with-cohere | 日付なし | ✅ |
| C16 | Cohere: Elasticsearch and Cohere（統合ガイド） | https://docs.cohere.com/docs/elasticsearch-and-cohere | 日付なし（内容は陳腐化） | ✅ |
| C17 | Cohere: Rerank 4 発表 | https://cohere.com/blog/rerank-4 | 2025-12-11 | ⚠️ 見出しのみ取得。**数値は引用不可** |
| C18 | Elastic: Hybrid search | https://www.elastic.co/docs/solutions/search/hybrid-search | 日付不明 | ✅ |
| C19 | Qdrant: Hybrid Queries | https://qdrant.tech/documentation/search/hybrid-queries/ | 日付不明 | ✅ |
| C20 | Qdrant: Working with miniCOIL | https://qdrant.tech/documentation/fastembed/fastembed-minicoil/ | 日付不明 | ✅ |
| C21 | Pinecone: Search overview | https://docs.pinecone.io/guides/search/search-overview | 日付不明 | ✅ |
| C22 | Pinecone: Introducing cascading retrieval | https://www.pinecone.io/blog/cascading-retrieval/ | 2024-12-02 | ✅ |
| C23 | Weaviate: Hybrid Search | https://weaviate.io/hybrid-search | 日付不明 | △ 製品ランディングのみ。**α=0.75・26〜31%改善は一次ページに追跡できず引用不可** |
| C24 | Google: Vertex AI RAG Engine hybrid search | — | — | ⚠️ 未取得。スニペットのみ |

### D. 論文・モデル・ベンチマーク

| # | 文献 | URL | 日付 | 確認 |
|---|---|---|---|---|
| D1 | Weller, Boratko, Naim, Lee: **On the Theoretical Limitations of Embedding-Based Retrieval**（LIMIT。Google DeepMind + JHU、**ICLR 2026 採択**） | https://arxiv.org/abs/2508.21038 ／ HTML v2 ／ コード https://github.com/google-deepmind/limit | v1 2025-08-28 / v2 2026-03-12 | ✅（要旨・データセット仕様・LIMIT full/small の両表を確認） |
| D2 | Chen, Xiao, Zhang, Luo, Lian, Liu: **M3-Embedding**（bge-m3） | https://arxiv.org/abs/2402.03216 | v1 2024-02-05 / **v5 2025-12-12** | ✅（要旨・仕様。MIRACL 表は HTML v5 経由） |
| D3 | Clavié: **JaColBERTv2.5**（自然言語処理 Vol.32 No.1, 2025 に学術誌版） | https://arxiv.org/abs/2407.20750 | 2024-07-30 | ✅（HTML v1 の Table 9） |
| D4 | Lassance, Déjean, Formal, Clinchant: **SPLADE-v3**（Naver Labs） | https://arxiv.org/abs/2403.06789 | 2024-03-11 | ✅（要旨） |
| D5 | Velev & Spitz: A Systematic Multi-Domain Evaluation of Document Retrievers（33 retrievers / 7 datasets） | https://arxiv.org/abs/2609.29455 | 2026-09-24 | ✅（要旨） |
| D6 | Geng, Wang, Ru, Yang: Towards Competitive Search Relevance For Inference-Free Learned Sparse Retrievers | https://arxiv.org/abs/2411.04403 | v1 2024-11-07 / v2 2025-07-01 | ✅（要旨。所属は未確認） |
| D7 | Xu, Feng, Tian, Ding, Cheong: **CSPLADE**（8B LLM バックボーンへの LSR スケール） | https://arxiv.org/abs/2504.10816 | v1 2025-04-15 / v3 2025-11-06 | △（要旨のみ。ベンチ数値なし） |
| D8 | Jang, Hong, Turner, Lim: Rescaling MLM-Head for Neural Sparse Retrieval（ModernBERT/Ettin 向け） | https://arxiv.org/abs/2606.18811 | 2026-06-17 | △（要旨のみ。ベンチ数値なし） |
| D9 | Takehi, Clavié, Lee, Shakir: **mxbai-edge-colbert-v0**（17M / 32M の後期相互作用） | https://arxiv.org/abs/2510.14880 | 2025-10-16 | △（要旨のみ） |
| D10 | Clavié, Lee, Shakir, Kato: **Latent Terms**（密 retriever から BM25 可能な疎語彙を SAE で抽出） | https://arxiv.org/abs/2605.29384 | 2026-05-28 | ✅（要旨 verbatim） |
| D11 | Tateno（hotchpotch）: **HAKARI-Bench**（35ベンチ・551タスク・43言語・5系統・55モデル。NanoJMTEB-v2 を含む） | https://arxiv.org/abs/2606.22778 | 2026-06-22 | △（HTML 取得。**マクロ数値は要再確認**） |
| D12 | Wang 他: **BM25 Wins at Scale**（28段の入れ子コーパス、約450倍。クロスオーバー約1,000万トークン） | https://arxiv.org/abs/2607.26497 | v1 2026-07-29 / v3 2026-07-31 | ✅（要旨・結論 verbatim） |
| D13 | Akarsu, Karaman, Mierbach: **From BM25 to Corrective RAG**（金融QA、23,088クエリ / 7,318文書、10戦略） | https://arxiv.org/abs/2604.01733 | 2026-04-02 | ✅（要旨。一部詳細は⚠️） |
| D14 | Subramanian 他（**Amazon**）: **Keyword search is all you need**（AAAI 2026） | https://arxiv.org/abs/2602.23368 ／ https://www.amazon.science/publications/ | 2025-12-19 提出 | ✅（要旨 verbatim。個別数値は⚠️） |
| D15 | xlang-ai: **BRIGHT**（推論集約的検索。ICLR 2025） | https://arxiv.org/abs/2407.12883 | 2024-07-16 | ⚠️ 数値はスニペットのみ |
| D16 | Li, Ohagi, Ri, Fukuchi, Shibata, Kawahara: **JMTEB / JMTEB-lite**（LREC 2026, pp. 7423–7434） | https://aclanthology.org/2026.lrec-1.588/ | 2026-05 | ⚠️ スニペットのみ |
| D17 | **cl-nagoya/ruri-v3-310m** モデルカード（JMTEB 表） | https://huggingface.co/cl-nagoya/ruri-v3-310m | 日付不明（arXiv 2409.07737, 2024-09-12 を引用） | ✅ |
| D18 | **cl-nagoya/ruri-v3-reranker-310m** モデルカード（JQaRA / JaCWIR / MIRACL 表） | https://huggingface.co/cl-nagoya/ruri-v3-reranker-310m | 日付不明 | ✅（本調査で直接再確認） |
| D19 | Tateno（hotchpotch）: 日本語リランカー v2 の評価 | https://secon.dev/entry/2025/05/08/100000-japanese-reranker-v2/ | 2025-05-08 | ✅ |
| D20 | taimo: 日本語 密／BM25(kuromoji)／SPLADE の3方向 RRF 比較（JMTEB 11タスク） | https://zenn.dev/taimo/articles/28a1d0eccbc199 | 2026-04-19 | ✅ ※**個人ブログ**。ベンダー／査読論文ではない |
| D21 | Hattori: LINE Conversation History Retrieval for Personal Memory RAG | https://arxiv.org/abs/2608.27809 | 2026-08-28 | ⚠️ コーパス言語が未解決。**日本語の証拠としては使わない** |

### 本調査で「見つからなかった」と確定したもの

- **Anthropic / OpenAI のいずれにも、語彙検索（lexical / sparse / BM25）を撤回・非推奨とする記述は存在しない。**
- **Anthropic の engineering 記事（全25本の完全目録を取得）に、2024-09-19 の Contextual Retrieval 以降、retrieval を主題にした記事は1本もない。**
- **OpenAI の API ドキュメント全文（5.35MB / 865見出し）に「BM25」という文字列は1度も出現しない。** ハイブリッドへの言及は1文のみ。blog 全文（30記事）には検索文脈でのヒットがゼロ。
- **2025〜2026年に OpenAI 自身が書いたハイブリッド検索／再ランクの Cookbook ノートブックは存在しない。**
- **両社とも、ハイブリッドの重みの推奨値を公開していない。** OpenAI は `embedding_weight` / `text_weight` の既定値・推奨値・実例を示さず、`hybrid_search` 省略時にハイブリッドが有効かも記述がない。
- **両社とも、ハイブリッド対密のみを自社スタック上で定量比較した数値を公開していない。**
- **Claude Code の公式ドキュメントは vector search / embedding search に肯定も否定もしていない（言及自体がない）。** 「Anthropic が公式に vector search を否定した」とする二次記事（複数確認）は、公式文書上の根拠を持たない。
- **SPLADE-v4 は存在しない。** SPLADE-v3（2024-03）が依然として参照実装。
- **JaColBERTv2.6 / v3 は存在しない。** v2.5（2024-07-30）が最新。
- **`hotchpotch/japanese-splade-v2` より新しい日本語の学習済みスパースモデルは見つからなかった。** 日本語の後期相互作用モデルも JaColBERTv2.5 以降のものは見つからなかった。
- **LIMIT 論文への形式的な反論（査読論文・arXiv）は見つからなかった**（2026-10-08 時点）。
- **小さく閉じた日本語コーパスにおける語彙チャネルの限界価値を直接測った研究は見つからなかった。** したがって自前の ablation が唯一の正しい判断根拠であり、本プロジェクトはそれを既に持っている。
- **`openai.com/index/*` と `help.openai.com/*` はこの環境から HTTP 403 で開けなかった**（curl / UA 変更でも不可）。`introducing-company-knowledge` 等の企業向け検索アーキテクチャの記述は未確認のまま。
