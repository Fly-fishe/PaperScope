# PaperScope 3.0 实施与开发集测试记录

日期 2026-12-21，分支 codex/paperscope-knowledge-graph。研究状态 Level 1 / exploratory / needs validation。此记录用于研发决策，未进入论文正式验证。

## 本地部署

- 服务地址 http://127.0.0.1:8010，扩展文献项目 ID 2（PaperScope 3.0 · RAG 科研开发文献库）。
- 本地模型服务配置保存于项目根目录 .env。该文件及模型权重、数据库、PDF、原始运行记录均被 Git 忽略。
- DeepSeek API 使用官方 OpenAI 兼容服务，模型 deepseek-flash，结构化 JSON 任务关闭思考模式并允许一次有限重试。初次复杂问答发生 JSON 截断，修改后重新完成实测。参考 https://api-docs.deepseek.com/guides/json_mode/ 和 https://api-docs.deepseek.com/guides/thinking_mode/。
- 原有 14 篇文献库继续保留，另建 39 篇、770 页开发文献库。25 篇新增文献来自 arXiv 和 ACL Anthology，来源地址、题名、文件 SHA-256 见 data/demo_papers/expanded_manifest.json。实际 3,309 个结构化文本块，其中 2,739 个非参考文献块建立了稠密索引。

## 已实施的算法及应用入口

| 功能 | 实际实现 |
|---|---|
| 证据覆盖融合 | 从原始检索与 Wiki 种子出发，按查询语义与关系来源、方向及节点度传播，记录图路径；原文候选包含版本、页码、字符跨度及文本哈希。 |
| 同源证据识别 | 规范化种子及邻接关系，最大分数归并完全相同的证据身份，保留同页不同跨度。 |
| 实验条件需求 | 规则抽取或 DeepSeek 规范化中英文查询，抽取显式命名实体与条件；候选中的条件匹配为启发式估计。 |
| 集合选择 | 用需求覆盖边际收益、排序分、论文多样性及预计 token 预算进行贪心选取；前端展示需求及预计覆盖。 |
| 科学结论对比 | 字段标准化、未知条件保留、LLM 显式条件提取，反向立场需经过条件可比性检查。 |
| Wiki 维护 | 新审核证据块依赖原文锚点版本，文献删除或锚点不一致使索引内容失效，页面提示失效并保留历史修订；对应锚点关系从当前检索中失效。 |
| 强语义基线 | BM25 + BGE-small-en-v1.5 量化 ONNX 稠密向量 + BGE-reranker-base 交叉编码器，本地 CPU。另提供搭载同一强基础的证据融合策略。 |

BGE-small-en 选型依据是当前 Windows CPU 环境的实际运行成本。它是轻量英语模型，尚未执行方案中的 BGE-M3 多语言全量基准。中文问题可由 DeepSeek 规范化为英文检索，生成阶段采用原问题语言。

模型来源及版本：
- Xenova/bge-small-en-v1.5，ea104dacec62c0de699686887e3f920caeb4f3e3。
- Xenova/bge-reranker-base，280bcc27a84e0b898c251e06fddb25171bd9b101。
- 量化模型哈希记录于 data/models/embed/manifest.json 及 data/models/rerank/manifest.json。2,739 块索引构建实测 149.5 秒。

## 22 道新开发题对照（新建文献级标签，非正式证据跨度金标）

固定最终返回 10 块，主要以人工设计的目标论文键统计。旧 Wiki 方法自身保留页级去重，其他被比较的新方法保留不同证据跨度。BGE 方法带有额外模型重排成本。表格数据取审核更新后的开发测试、语义对照测试（分别运行，CPU 并行及缓存状态影响耗时）。测试过程中选取一条已校验的 KG2RAG Wiki 候选用于更新闭环工程验证，旧数据保存在 before-review 结果文件，审核后重跑了非语义方法。评价用途仅为开发诊断；正式验证应冻结 Wiki snapshot 并使用独立问题和实际证据组标注。

| 方法 | Recall@5 | 论文覆盖@10 | 全部目标论文@10 | nDCG@10 | 多论文全覆盖 | 平均 ms |
|---|---:|---:|---:|---:|---:|---:|
| bm25 | 0.8409 | 0.9318 | 0.8636 | 0.8484 | 0.7000 | 49.9 |
| lsa | 0.8409 | 0.9773 | 0.9545 | 0.8664 | 0.9000 | 23.8 |
| dynamic | 0.8864 | 0.9318 | 0.8636 | 0.8697 | 0.7000 | 106.8 |
| legacy_wiki | 0.9318 | 0.9773 | 0.9545 | 0.9037 | 0.9000 | 762.1 |
| evidence | 0.8636 | 0.9773 | 0.9545 | 0.8886 | 0.9000 | 177.3 |
| no_wiki | 0.8864 | 0.9545 | 0.9091 | 0.8808 | 0.8000 | 120.7 |
| no_graph | 0.9318 | 0.9773 | 0.9545 | 0.8961 | 0.9000 | 164.0 |
| fixed_graph_weights | 0.8864 | 0.9773 | 0.9545 | 0.8898 | 0.9000 | 146.6 |
| no_identity | 0.8636 | 0.9773 | 0.9545 | 0.8886 | 0.9000 | 174.8 |
| no_coverage | 0.8636 | 0.9318 | 0.8636 | 0.8653 | 0.7000 | 185.2 |
| always_graph | 0.8636 | 0.9773 | 0.9545 | 0.8999 | 0.9000 | 208.8 |
| semantic | 0.8409 | 1.0000 | 1.0000 | 0.9046 | 1.0000 | 4324.3 |
| evidence_semantic | 0.8864 | 0.9545 | 0.9091 | 0.8943 | 0.8000 | 7568.4 |

### 结果分析

1. 融合候选相对现有动态原文检索，开发题目标论文覆盖从 0.9318 到 0.9773，多论文全部覆盖从 0.70 到 0.90；现有 Wiki 基线也达到 0.90。候选的 nDCG 仍低于原 Wiki 基线，但本次平均延迟较低，需在统一运行条件下复核。
2. 移除覆盖集合选择后，多论文全覆盖从 0.90 降到 0.70。该机制存在探索性收益线索。移除 Wiki 后多论文全覆盖降到 0.80。移除图谱或使用固定图权重未出现稳定性能恶化，证据身份归并消融未在自然语料中出现差异。
3. 强语义平面检索覆盖达到 1.00、nDCG 为 0.9046；同语义基础上的证据融合覆盖 0.9545、nDCG 0.8943，成本也更高。这是重要反证，表明当前图扩展与集合排序尚需改进。不能将候选算法写成超越强基线。
4. 当前数据集问题以方法定位、论文比较为主，标注为开发者设计的文献级目标，未进行独立双标与证据组金标。准确性、条件适用性与稳健性仍需公共数据和人工证据标注验证。

## 实际 DeepSeek 问答与 Wiki 联动

4 道问题真实调用，禁止抽取式回退。三道科研题成功回答，1 道库外题返回 insufficient_evidence。引文 11 + 8 + 7 = 26 条全部通过原文文件、SHA-256 和位置摘录核验。该核验属于来源完整性检查，不能代替人工语义蕴含核验。

| 问题 | 状态 | 引文 | 实际耗时 |
|---|---|---:|---:|
| KG2RAG 是怎样利用知识图谱进行文本块扩展和组织的？ | answered | 11 | 8.5 s |
| Compare HippoRAG and KG2RAG in terms of retrieval and graph use. | answered | 8 | 6.1 s |
| LightRAG 如何进行增量更新？ | answered | 7 | 6.7 s |
| 库外企鹅疟疾疫苗问题 | insufficient_evidence | 0 | 4.8 s |

知识抽取针对公开 KG2RAG 论文生成 8 条候选，均通过原文锚点核验。审核其中 KG-guided chunk expansion 方法证据，创建 Wiki 页 ID 91、修订 2、锚点 168，随后该 Wiki 可由知识检索再次命中。其余 7 条保留待审核。两篇论文的真实 LLM 条件比较也完成，明确缺失条件保留 unknown。

工程测试最终 30 个 pytest 测试通过，包括证据身份、不同跨度、覆盖预算、条件归一化、Wiki 引用失效、数据权限和旧功能回归。前端 TypeScript 检查、Vite production build 通过。语义基线真实运行，底层使用本地模型。运行环境保持原有服务与新服务分开。

## 复现命令（在 D:/PaperScope 中执行）

- .venv/Scripts/python.exe scripts/expand_research_corpus.py
- .venv/Scripts/python.exe -m pip install -r backend/requirements-semantic.txt
- .venv/Scripts/python.exe scripts/fetch_semantic_models.py
- .venv/Scripts/python.exe scripts/build_semantic_index.py --project 2
- .venv/Scripts/python.exe experiments/v3_pilot.py --project 2
- .venv/Scripts/python.exe experiments/v3_pilot.py --project 2 --semantic
- .venv/Scripts/python.exe scripts/smoke_v3.py --project 2
- .venv/Scripts/python.exe -m pytest backend/tests -q
- npm run build（frontend）
- .venv/Scripts/python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8010

本地原始记录：
- data/dev_v2/v3-retrieval-pilot-before-review.json
- data/dev_v2/v3-retrieval-pilot.json
- data/dev_v2/v3-semantic-pilot.json
- data/dev_v2/v3-deepseek-smoke.json
- data/dev_v2/v3-condition-smoke.json

## 后续验证边界

当前完成候选工程、Level 1 开发集与真实 API 使用。尚未进行公共 LitTraceQA/QASPER 等正式证据组评价、独立双标、完整外部 GraphRAG 官方实现对比、版本自动语义修复与增量维护成本实验，也未完成 BGE-M3 的完整强模型对照。相同来源身份的鲁棒性目前仅有确定性回归测试，专门的重复表示/图噪声系统扰动研究待开展。未接触 MOOC 冻结测试集。

下一轮科研候选验证重点应是强语义模型下的图扩展噪声控制和条件级证据集合选择，使用冻结的图、候选池和可定位证据标注。正式结论需按 Level 2 和 Level 3 协议验证。

最终部署复核：服务首页 HTTP 200、健康检查 ok；扩展项目共有 64 个知识节点、505 条有效图关系、64 个 Wiki 页面。真实 API 分别运行 semantic 与 evidence_semantic，均返回 5 条证据；随后使用 evidence_semantic + DeepSeek 完成中文 KG2RAG 与 HippoRAG 比较问答，返回 5 条全部通过原文校验的引文。此为附加端到端工程测试，独立于前述 4 题记录。
