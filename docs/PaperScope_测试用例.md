# PaperScope 测试用例

| 项目 | 内容 |
|---|---|
| 版本 | v1（2026-12-29） |
| 被测分支 | `fix/project-delete-citations`（基于 `codex/paperscope-knowledge-graph` @ `667cb9b`） |
| 被测服务 | http://127.0.0.1:8011，数据目录 `data/dev_v2` |
| 测试环境 | macOS，Python 3.14（`.venv`），FastAPI 0.168.1 / SQLite（FTS5）/ pypdf 6.21.4，Node 23.11 + Vite 6.2.2 |
| 测试账号 | 自动注册的测试用户（owner）、只读成员（viewer）、非成员（outsider）；演示账号 `demo@example.com` / `demo12345` |
| 测试数据 | 4 篇自建 Markdown（dense/sparse/rag/context，2020–2024）+ 演示 PDF `dpr.pdf`（13 页） |

## 结果汇总

| 类别 | 用例数 | 结果 | 说明 |
|---|---:|---|---|
| API 功能用例（AUTH/PROJ/DOC/SRCH/ANS/CMP/REV/KG/WIKI/READ/JOB/SYS） | 158 | 158 通过 | `scripts/functional_check.py` 对运行中的服务执行，本轮两次运行均全部通过 |
| 后端单元/接口测试（pytest） | 32 | 32 通过 | `backend/tests`（含本轮新增 2 个回归用例） |
| 创新点功能验证（INNO） | 31 | 31 通过 | `scripts/innovation_check.py`，覆盖 P1 证据身份/条件覆盖/融合检索、P2 条件感知比较、P3 版本感知 Wiki 维护；另有 1 项覆盖变化观测 |
| 边界/权限/安全测试（EDGE/PERM/SEC） | 58 | 58 通过 | `scripts/edge_security_check.py`：空状态与输入边界、多格式导入与失败状态、角色权限矩阵、注入/XSS 存储/响应头/错误泄露/IDOR |
| 演示流程冒烟（smoke_demo） | 1 套 | 通过 | 14/14 篇文献、219 页；7 道问答（含 1 道正确拒答）、1 次比较、1 次综述与趋势 |
| 前端构建检查 | 1 | 通过 | `vue-tsc --noEmit && vite build` |
| 浏览器 UI 手工用例（UI） | 20 | 待人工执行 | 本轮环境未安装 Playwright（Python 3.14 无可用 wheel），仓库自带 `tests/e2e/*` 可在旧版 Python 环境执行 |

本轮发现并修复的缺陷（完整缺陷报告、复现步骤与根因分析见 [PaperScope_缺陷记录.md](PaperScope_缺陷记录.md)）：

| 缺陷编号 | 标题 | 严重级别 | 状态 | 修复提交 | 回归用例 |
|---|---|---|---|---|---|
| BUG-001 | 删除含问答记录的项目返回 500（外键约束失败） | S2 严重 | 已关闭 | `7e6465a` | PROJ-14、pytest `test_delete_project_removes_citations_and_knowledge` |
| BUG-002 | 删除含引用回答的会话返回 500（外键约束失败） | S2 严重 | 已关闭 | `635118d` | ANS-20、pytest `test_delete_conversation_with_citations` |

## 用例执行约定

- 编号规则：`模块-序号`。下表操作未特别说明时均使用 owner 账号的 Bearer token 与本次测试项目。
- 状态：**通过** = 本轮已执行且符合预期；**待人工执行** = 需在浏览器中人工核对。
- 复现命令：

```sh
cd ~/Downloads/PaperScope
.venv/bin/python -m pytest backend/tests -q
.venv/bin/python scripts/functional_check.py --base http://127.0.0.1:8011
.venv/bin/python scripts/smoke_demo.py --base http://127.0.0.1:8011
.venv/bin/python scripts/innovation_check.py --base http://127.0.0.1:8011
.venv/bin/python scripts/edge_security_check.py --base http://127.0.0.1:8011
```

## 1. 账户与认证（AUTH）

| 编号 | 用例 | 操作 | 预期结果 | 结果 |
|---|---|---|---|---|
| AUTH-01 | 注册新账号 | POST /auth/register（合法 username/email/password） | 201，返回 token 与 user | 通过 |
| AUTH-02 | 重复邮箱注册 | 用已注册邮箱再次 POST /auth/register | 409 | 通过 |
| AUTH-03 | 弱密码被拒绝 | POST /auth/register，password 长度 3 | 422 | 通过 |
| AUTH-04 | 非法邮箱被拒绝 | POST /auth/register，email=not-an-email | 422，error.code=invalid_email | 通过 |
| AUTH-05 | 正确凭据登录 | POST /auth/login | 200，返回 token 与 user | 通过 |
| AUTH-06 | 错误密码登录 | POST /auth/login，错误密码 | 401，error.code=invalid_credentials | 通过 |
| AUTH-07 | 未认证访问 | GET /auth/me，不带 token | 401 | 通过 |
| AUTH-08 | 登出后 token 失效 | 登录→POST /auth/logout→GET /auth/me | 登出 200；随后 /auth/me 401 | 通过 |
| AUTH-09 | 演示账号信息 | GET /auth/demo | 200，email=demo@example.com | 通过 |

## 2. 项目管理与权限（PROJ）

| 编号 | 用例 | 操作 | 预期结果 | 结果 |
|---|---|---|---|---|
| PROJ-01 | 创建项目 | POST /projects {name, description} | 201，返回项目 id | 通过 |
| PROJ-02 | 空项目名被拒绝 | POST /projects {name: ""} | 422 | 通过 |
| PROJ-03 | 项目列表 | GET /projects | 包含新建项目 | 通过 |
| PROJ-04 | 项目详情 | GET /projects/{id} | 200，members 含 owner | 通过 |
| PROJ-05 | 修改项目描述 | PATCH /projects/{id} | 200，description 已更新 | 通过 |
| PROJ-06 | 非成员访问项目 | outsider GET /projects/{id} | 404 | 通过 |
| PROJ-07 | 非成员项目列表 | outsider GET /projects | 不含该项目 | 通过 |
| PROJ-08 | 添加只读成员 | POST /projects/{id}/members {email, role: viewer} | 201 | 通过 |
| PROJ-09 | 添加不存在邮箱成员 | POST /projects/{id}/members，未知邮箱 | 404 | 通过 |
| PROJ-10 | 只读成员查看项目 | viewer GET /projects/{id} | 200 | 通过 |
| PROJ-11 | 只读成员修改项目 | viewer PATCH /projects/{id} | 403 | 通过 |
| PROJ-12 | 只读成员删除项目 | viewer DELETE /projects/{id} | 403 | 通过 |
| PROJ-13 | 非成员检索项目 | outsider POST /projects/{id}/search | 404 | 通过 |
| PROJ-14 | 删除含问答引用/图谱/Wiki 的项目 | owner DELETE /projects/{id}，随后 GET | 删除 200，随后 404（BUG-01 回归） | 通过 |

## 3. 文献导入与解析（DOC）

| 编号 | 用例 | 操作 | 预期结果 | 结果 |
|---|---|---|---|---|
| DOC-01 | 批量上传 Markdown | POST /projects/{id}/documents，4 个 .md 文件 | 202，accepted 4 个 | 通过 |
| DOC-02 | 文档索引完成 | 轮询 GET /projects/{id}/documents | 4 篇均为 indexed | 通过 |
| DOC-03 | 生成文本分块 | 查看文档 chunks 字段 | 每篇 chunks > 0 | 通过 |
| DOC-04 | 按年份筛选 | GET /documents?year=2020 | 仅 dense.md | 通过 |
| DOC-05 | 按关键词筛选 | GET /documents?q=BM25 | 含 sparse.md | 通过 |
| DOC-06 | 修改标签/元数据 | PATCH /documents/{id} {tags: [retrieval, dense]} | 200，tags 更新 | 通过 |
| DOC-07 | 按标签筛选 | GET /documents?tag=dense | 仅该文献 | 通过 |
| DOC-08 | 文档详情 | GET /documents/{id} | 任务 completed；sections 含 fixed 与 structural | 通过 |
| DOC-09 | 查询索引任务 | GET /projects/{id}/tasks/{task_id} | status=completed | 通过 |
| DOC-10 | 上传 PDF | POST /documents，dpr.pdf | 202，accepted | 通过 |
| DOC-11 | PDF 索引结果 | 轮询文档状态 | indexed，pages=13，location_unit=pdf_page | 通过 |
| DOC-12 | 重复文件上传 | 再次上传相同内容 dense.md | 409，error.code=duplicate | 通过 |
| DOC-13 | 不支持的文件类型 | 上传 run.exe | 415 | 通过 |
| DOC-14 | 伪装 PDF | 上传非 PDF 内容但命名为 fake.pdf | 415（签名校验） | 通过 |
| DOC-15 | 空文件 | 上传 empty.md（0 字节） | 400 | 通过 |
| DOC-16 | 路径穿越文件名 | 上传文件名 `../../evil.md` | 202，文件名被清洗为 evil.md | 通过 |
| DOC-17 | 读取 PDF 页面文本 | GET /documents/{pdf_id}/pages/1 | 200，返回正文文本 | 通过 |
| DOC-18 | 越界页码 | GET /documents/{pdf_id}/pages/999 | 404 | 通过 |
| DOC-19 | 下载原文件 | GET /documents/{pdf_id}/file | 200，内容以 %PDF 开头 | 通过 |
| DOC-20 | 重建索引 | POST /documents/{id}/reindex | 202，返回 task_id | 通过 |
| DOC-21 | 重建索引完成 | 轮询文档状态 | 恢复 indexed | 通过 |
| DOC-22 | 删除文档后不可检索 | 上传含哨兵词文献→检索命中→删除→再检索/查列表 | 删除后检索无该文档、列表不含 | 通过 |

## 4. 智能检索（SRCH）

| 编号 | 用例 | 操作 | 预期结果 | 结果 |
|---|---|---|---|---|
| SRCH-01 | BM25 检索 | POST /search {method: bm25, k: 5} | 200，结果非空 | 通过 |
| SRCH-02 | 向量(dense)检索 | POST /search {method: dense, k: 5} | 200，结果非空 | 通过 |
| SRCH-03 | 固定权融合检索 | POST /search {method: fixed, k: 5} | 200，结果非空 | 通过 |
| SRCH-04 | 动态融合检索 | POST /search {method: dynamic, k: 5} | 200，结果非空 | 通过 |
| SRCH-05 | Wiki 融合检索 | POST /search {method: wiki, k: 5} | 200，结果非空 | 通过 |
| SRCH-06 | 证据覆盖融合检索 | POST /search {method: evidence, k: 5} | 200，结果非空 | 通过 |
| SRCH-07 | 语义模型未安装 | POST /search {method: semantic} | 409，error.code=semantic_unavailable | 通过 |
| SRCH-08 | 语义证据检索未安装 | POST /search {method: evidence_semantic} | 409，error.code=semantic_unavailable | 通过 |
| SRCH-09 | 限定文献范围 | POST /search 带 document_ids=[rag_id] | 结果 document_id 只属于该文献 | 通过 |
| SRCH-10 | 查询过短 | POST /search {query: "a"} | 422 | 通过 |
| SRCH-11 | k 下界非法 | POST /search {k: 0} | 422 | 通过 |
| SRCH-12 | k 上界可用 | POST /search {k: 50} | 200 | 通过 |
| SRCH-13 | 查询需求解析模式 | POST /search {method: evidence, query_mode: rules} | 200 | 通过 |

## 5. 证据问答与引用（ANS）

| 编号 | 用例 | 操作 | 预期结果 | 结果 |
|---|---|---|---|---|
| ANS-01 | 抽取式问答 | POST /answers {question: "What are in-batch negatives..."} | 200，status=answered，citations ≥ 1 | 通过 |
| ANS-02 | 引用回源核验 | 检查 citations[].verified | 全部 true | 通过 |
| ANS-03 | 证据置信度评分 | 检查回答 confidence 字段 | 非空 | 通过 |
| ANS-04 | 证据详情 | GET /evidence/{id} | 200，verification.verified=true | 通过 |
| ANS-05 | 库外问题拒答 | POST /answers 问 Halley 彗星偏心率 | status=insufficient_evidence，无引用 | 通过 |
| ANS-06 | 追问沿用会话 | 带 conversation_id 再次 POST /answers | 200，返回相同 conversation_id | 通过 |
| ANS-07 | 不存在的会话 | POST /answers {conversation_id: 999999} | 404，conversation_not_found | 通过 |
| ANS-08 | 读取历史回答 | GET /answers/{message_id} | 200，问题与回答一致 | 通过 |
| ANS-09 | 回答反馈 | POST /answers/{id}/feedback {rating: 5} 后回读 | 反馈已保存 rating=5 | 通过 |
| ANS-10 | 收藏回答 | POST /answers/{id}/favorite?value=true | favorite=true | 通过 |
| ANS-11 | 导出回答 | GET /answers/{id}/export | 200，含"## 引用"与问题文本 | 通过 |
| ANS-12 | 会话列表 | GET /conversations | 含新会话 | 通过 |
| ANS-13 | 会话详情 | GET /conversations/{id} | 200，包含历史消息 | 通过 |
| ANS-14 | Wiki 检索问答 | POST /answers {retrieval_method: wiki} | 200，状态合法 | 通过 |
| ANS-15 | 证据检索问答 | POST /answers {retrieval_method: evidence} | 200，状态合法 | 通过 |
| ANS-16 | 限定问答文献 | POST /answers {document_ids: [dense_id]} | 引用 document_id 仅属于该文献 | 通过 |
| ANS-17 | 不存在的证据 ID | GET /evidence/not-a-real-id | 404 | 通过 |
| ANS-18 | 未配置 LLM 时 llm 引擎 | POST /answers {engine: llm} | 200，状态明确（answered/insufficient_evidence/model_unavailable） | 通过 |
| ANS-19 | 只读成员提问 | viewer POST /answers | 403 | 通过 |
| ANS-20 | 删除会话 | DELETE /conversations/{id} 后再 GET | 删除 200，随后 404（BUG-02 回归） | 通过 |

## 6. 多论文观点比较（CMP）

| 编号 | 用例 | 操作 | 预期结果 | 结果 |
|---|---|---|---|---|
| CMP-01 | 两篇论文比较 | POST /comparisons {claim, document_ids: [dense, sparse]} | 200，papers=2，含 conflict.level | 通过 |
| CMP-02 | 少于 2 篇被拒绝 | POST /comparisons，document_ids 仅 1 个 | 422 | 通过 |
| CMP-03 | 读取比较结果 | GET /comparisons/{id} | 200，claim 一致 | 通过 |
| CMP-04 | 比较历史列表 | GET /comparisons | 含本次记录 | 通过 |
| CMP-05 | 不存在文献比较 | document_ids=[999999, 999998] | 422 | 通过 |
| CMP-06 | 3 篇及以上比较 | document_ids 3 篇 | 200，papers=3 | 通过 |
| CMP-07 | 只读成员发起比较 | viewer POST /comparisons | 403 | 通过 |

## 7. 综述与研究趋势（REV）

| 编号 | 用例 | 操作 | 预期结果 | 结果 |
|---|---|---|---|---|
| REV-01 | 生成综述 | POST /reviews {k: 2} | 200，含 topics/draft/sources | 通过 |
| REV-02 | 年度分布 | 检查 corpus_by_year | 含 2020、2021 | 通过 |
| REV-03 | 综述详情 | GET /reviews/{id} | 200，revision=1 | 通过 |
| REV-04 | 保存草稿 | PUT /reviews/{id}/draft {base_revision: 1} | 200，revision=2 | 通过 |
| REV-05 | 旧版本冲突 | 再用 base_revision=1 保存 | 409，revision_conflict | 通过 |
| REV-06 | 修订历史 | GET /reviews/{id}/revisions | 版本号倒序 [2, 1] | 通过 |
| REV-07 | BibTeX 导出 | GET /reviews/{id}/bibtex | 200，含 @misc{paperscope | 通过 |
| REV-08 | 趋势分析 | GET /trends | 200，含 corpus_by_year/topics/warnings | 通过 |
| REV-09 | 综述历史列表 | GET /reviews | 含本次综述 | 通过 |
| REV-10 | 趋势年份区间 | GET /trends?year_from=2020&year_to=2022 | corpus_by_year ⊆ {2020, 2021} | 通过 |
| REV-11 | 只读成员生成综述 | viewer POST /reviews | 403 | 通过 |
| REV-12 | 项目统计 | GET /stats | 200，documents.n ≥ 5 且 citations > 0 | 通过 |
| REV-13 | 文献不足生成综述 | 单文献项目 POST /reviews | 422，insufficient_documents | 通过 |

## 8. 知识图谱（KG）

| 编号 | 用例 | 操作 | 预期结果 | 结果 |
|---|---|---|---|---|
| KG-01 | 自动生成论文/主题节点 | GET /projects/{id}/graph | 含 ≥5 个 paper 节点、≥1 个 topic 节点 | 通过 |
| KG-02 | 自动生成图谱关系 | GET /graph | edges 非空 | 通过 |
| KG-03 | 种子局部图 | GET /graph?seed={node}&hops=1 | 200，返回子图 | 通过 |
| KG-04 | 节点类型过滤 | GET /graph?kinds=paper | 仅返回 paper 节点 | 通过 |
| KG-05 | 节点详情 | GET /graph/nodes/{id} | 含 wiki_id 与 neighbors | 通过 |
| KG-06 | 关系缺少原文证据 | POST /graph/edges {relation: USES_METHOD}（无 anchor） | 400，source_required | 通过 |
| KG-07 | 带原文锚点创建关系 | POST /graph/edges + 有效 anchor | 201，verification.verified=true | 通过 |
| KG-08 | 非法关系类型 | relation=INVALID_REL | 400，invalid_relation | 通过 |
| KG-09 | 自环关系 | source_id=target_id | 400，invalid_relation | 通过 |
| KG-10 | 图谱路径查询 | POST /graph/paths {source, target, hops: 2} | 200 | 通过 |
| KG-11 | 保存/列出图谱视图 | POST /graph/views 后 GET /graph/views | 200，含新视图 | 通过 |
| KG-12 | 关系详情 | GET /graph/edges/{id} | 200 | 通过 |
| KG-13 | 删除自建关系 | DELETE /graph/edges/{id} | 200 | 通过 |
| KG-14 | 删除派生关系被拒 | DELETE 元数据生成的 ADDRESSES 边 | 409，derived_edge | 通过 |
| KG-15 | 图谱检索 | POST /graph/search | 200，含 scope 与 retrieval | 通过 |
| KG-16 | 图谱问答 | POST /graph/answer | 200，含 status 与 citations | 通过 |
| KG-17 | 条件感知主张比较 | POST /claims/compare {left, right} | 200，返回结构化比较结果 | 通过 |
| KG-18 | 多论文证据矩阵 | POST /knowledge/matrix {document_ids: 2 篇} | 200，5 个维度、2 篇论文 | 通过 |
| KG-19 | 研究洞察 | GET /knowledge/insights | 200，含 yearly 与 coverage | 通过 |
| KG-20 | 知识状态统计 | GET /knowledge/status | 200，nodes/pages > 0，model=false | 通过 |

## 9. Wiki 与证据提案（WIKI）

| 编号 | 用例 | 操作 | 预期结果 | 结果 |
|---|---|---|---|---|
| WIKI-01 | 新建 Wiki 页面（方法节点） | POST /wiki/pages {title, kind: method} | 201，revision=1，含 node_id | 通过 |
| WIKI-02 | 新建 Wiki 页面（主题节点） | POST /wiki/pages {title, kind: topic} | 201，含 id | 通过 |
| WIKI-03 | 编辑 Wiki | PATCH /wiki/pages/{id}（含内部链接） | 200，revision=2 | 通过 |
| WIKI-04 | 旧修订号编辑冲突 | PATCH base_revision=1 | 409 | 通过 |
| WIKI-05 | 修订历史 | GET /wiki/pages/{id}/revisions | 200，≥2 条 | 通过 |
| WIKI-06 | 内部链接生成回链 | GET 被链接页面 detail | backlinks 含来源页面 | 通过 |
| WIKI-07 | 页面列表过滤 | GET /wiki/pages?q=Alpha | 含目标页面 | 通过 |
| WIKI-08 | 一致性检查 | GET /wiki/lint | 200，含 unresolved_links / isolated_pages | 通过 |
| WIKI-09 | 导出 Obsidian Vault | GET /wiki/export | 200，ZIP 含 00-index.md、manifest.json | 通过 |
| WIKI-10 | Wiki 检索命中新修订 | POST /search {method: wiki, query: 唯一 token} | wiki_results 含该页 | 通过 |
| WIKI-11 | 提交证据提案 | POST /wiki/evidence-proposals（有效锚点） | 201，state=pending | 通过 |
| WIKI-12 | 重复提案去重 | 再次提交同一提案 | 返回 duplicate=true，不新建 | 通过 |
| WIKI-13 | 审核接受提案 | POST /knowledge/proposals/{id}/decision {accept: true} | 200，Wiki revision 增加 | 通过 |
| WIKI-14 | 审核后内容可检索 | Wiki 检索提案备注词 | 命中该 Wiki 页面 | 通过 |
| WIKI-15 | 重复审核已处理提案 | 再次 decision | 404，proposal_missing | 通过 |
| WIKI-16 | 过期提案接受冲突 | 提案后编辑 Wiki，再接受旧提案 | 409 | 通过 |
| WIKI-17 | 拒绝提案 | decision {accept: false} | 200，Wiki 不变 | 通过 |
| WIKI-18 | 提案状态列表 | GET /knowledge/proposals | accepted / rejected 状态正确 | 通过 |
| WIKI-19 | 只读成员创建 Wiki | viewer POST /wiki/pages | 403 | 通过 |
| WIKI-20 | 非成员访问 Wiki | outsider GET /wiki/pages/{id} | 404 | 通过 |

## 10. 阅读器（READ）

| 编号 | 用例 | 操作 | 预期结果 | 结果 |
|---|---|---|---|---|
| READ-01 | 阅读器初始状态 | GET /reader/{pdf_id} | 200，document/state/wiki_id 完整 | 通过 |
| READ-02 | 进度与收藏持久化 | PUT /reader/{id}/progress {page: 2, favorite: true} | 回读 state.page=2，favorite=true | 通过 |
| READ-03 | 带原文证据的笔记 | POST /reader/{id}/notes + 有效 anchor | 201，笔记 evidence.verified=true | 通过 |
| READ-04 | 锚点属于其他文献 | 用另一文献的 anchor 创建笔记 | 400，invalid_anchor | 通过 |
| READ-05 | 编辑笔记 | PATCH /reader/{id}/notes/{note_id} | 200，正文与颜色更新 | 通过 |
| READ-06 | 笔记用户隔离 | 另一成员 GET /reader/{id} | 看不到他人笔记 | 通过 |
| READ-07 | 删除笔记 | DELETE /reader/{id}/notes/{note_id} | 200，列表不再包含 | 通过 |

## 11. 知识抽取任务与外部元数据（JOB）

| 编号 | 用例 | 操作 | 预期结果 | 结果 |
|---|---|---|---|---|
| JOB-01 | 未配置 LLM 时抽取 | POST /knowledge/ingest | 409，model_unavailable | 通过 |
| JOB-02 | 任务列表 | GET /knowledge/jobs | 200，返回列表 | 通过 |
| JOB-03 | 取消不存在任务 | POST /knowledge/jobs/999999/cancel | 200（空操作） | 通过 |
| JOB-04 | 重试不可重试任务 | POST /knowledge/jobs/999999/retry | 409 | 通过 |
| JOB-05 | 非法 DOI | POST /knowledge/external {doi: not-a-doi} | 400，invalid_doi | 通过 |
| JOB-06 | 外部论文元数据创建/去重 | POST /knowledge/external 两次同一 DOI | 首次 201 含 wiki_id，重复返回同一 id | 通过 |
| JOB-07 | Crossref 元数据检索 | POST /knowledge/discover {query} | 200 或 503（外部依赖，环境相关） | 通过 |

## 12. 系统与评测（SYS）

| 编号 | 用例 | 操作 | 预期结果 | 结果 |
|---|---|---|---|---|
| SYS-01 | 健康检查 | GET /health | 200 {"status": "ok"} | 通过 |
| SYS-02 | 系统信息 | GET /system | 200，含 engines 与 versions | 通过 |
| SYS-03 | 评测记录列表 | GET /evaluation/runs | 200，返回列表 | 通过 |
| SYS-04 | 非法 run_id | GET /evaluation/runs/bad!id | 400 或 404 | 通过 |
| SYS-05 | 不存在的评测记录 | GET /evaluation/runs/no-such-run-xyz | 404 | 通过 |
| SYS-06 | 普通用户启动评测 | POST /evaluation/runs | 403 | 通过 |

## 13. 浏览器 UI 用例（人工执行）

以下用例在浏览器中操作 http://127.0.0.1:8011，使用演示账号登录演示项目「检索增强生成（RAG）文献库」（14 篇、219 页）执行；本轮未自动化，标记为待人工执行。仓库自带 `tests/e2e/ui_flow.py`、`tests/e2e/v2_flow.py`、`tests/e2e/light_fusion_flow.py` 可在具备 Playwright 的环境补跑。

| 编号 | 用例 | 操作步骤 | 预期结果 | 结果 |
|---|---|---|---|---|
| UI-01 | 登录/登出 | 打开首页未登录→跳转登录页；输入正确/错误凭据；登录后退出 | 未登录重定向；错误密码有提示；登录成功进入项目列表；退出后回到登录页 | 待人工执行 |
| UI-02 | 项目列表与新建 | 查看项目卡片；新建项目并改名/删除 | 新建后出现在列表；删除有确认；删除后消失 | 待人工执行 |
| UI-03 | 导入演示文献 | 触发演示项目导入，等待索引完成 | 文献库显示 14 篇、状态已索引 | 待人工执行 |
| UI-04 | 文献库 | 查看文献表格；按标签/年份/状态筛选；搜索关键词；查看详情与分块统计 | 筛选结果正确；空结果有空状态提示 | 待人工执行 |
| UI-05 | 文献上传 | 上传 PDF/Markdown；上传重复文件/不支持类型/空文件 | 成功显示任务进度至完成；错误文件给出对应错误提示 | 待人工执行 |
| UI-06 | 文献删除与重建索引 | 删除一篇文献；对某文献点重建索引 | 删除后列表与检索不再出现；重建后状态恢复已索引 | 待人工执行 |
| UI-07 | 智能检索页 | 切换 bm25/dense/fixed/dynamic/wiki/evidence 方法检索同一问题 | 每种方法展示排名结果、分数与证据摘录；无结果时有提示 | 待人工执行 |
| UI-08 | 问答页-正常回答 | 提问演示问题 | 展示分句答案、引用侧栏、置信度评分；引用标为已核验 | 待人工执行 |
| UI-09 | 问答页-证据不足 | 提库外问题（如 Halley 彗星） | 显示证据不足提示，不伪造回答 | 待人工执行 |
| UI-10 | 问答页-引用回源 | 点击引用项，跳转原文所在页并高亮摘录 | 打开对应文献页，定位到摘录文本 | 待人工执行 |
| UI-11 | 问答历史与反馈 | 连续追问形成会话；刷新后重开会话；提交反馈/收藏/导出 | 历史消息与引用完整保留；反馈/收藏状态保存；导出内容正确 | 待人工执行 |
| UI-12 | 观点比较页 | 选择 2 篇以上文献输入主张并比较；查看历史比较 | 展示各文献立场、冲突等级、分布与原文依据 | 待人工执行 |
| UI-13 | 综述页 | 生成综述；编辑草稿；查看修订历史；导出 BibTeX | 草稿可保存且版本递增；冲突提示重新加载；导出内容完整 | 待人工执行 |
| UI-14 | 趋势与统计页 | 查看主题趋势图、年度统计与项目统计卡片 | 图表与计数和文献数据一致 | 待人工执行 |
| UI-15 | 知识图谱页 | 打开图谱：缩放/平移/布局切换/点选节点；查看节点详情与关系来源；保存视图；全屏；移动端宽度 | 图谱渲染正常，选中节点显示 Wiki 当前修订、回链与证据入口；视图可保存 | 待人工执行 |
| UI-16 | Wiki 页 | 新建/编辑 Wiki 页面（含 [[内部链接]]）；查看回链与修订历史；运行一致性检查；导出 Vault | 编辑生成新修订；回链更新；导出 ZIP 可下载 | 待人工执行 |
| UI-17 | Wiki 检索融合与提案审核 | 用 method=wiki 检索；从检索结果"补充 Wiki"提交提案；在审核界面接受/拒绝 | 提案进入待审核列表；接受后 Wiki 正文更新并可被检索命中 | 待人工执行 |
| UI-18 | 阅读器 | 打开 PDF：翻页、缩放、缩略图；选中文本创建笔记；编辑/删除笔记；切换原排版/文本模式 | PDF 正常渲染；笔记带证据定位；刷新后进度与笔记保留 | 待人工执行 |
| UI-19 | 洞察页/研究页 | 查看年度分布、主题覆盖、证据矩阵与文献对照 | 数据与文献元数据一致；空数据有占位提示 | 待人工执行 |
| UI-20 | 权限与窄屏 | outsider 登录看不到项目；viewer 登录隐藏写操作；390px 宽度浏览各页面 | 权限界面正确；窄屏无横向溢出、主要操作可达 | 待人工执行 |

## 14. 创新点功能验证（INNO）

对应 `docs/PaperScope_3.0_核心算法研究与对比实验方案.md` 的三个算法方向：P1 证据身份与实验条件覆盖驱动的融合检索、P2 条件约束下的跨论文结论比较、P3 可溯源的版本感知增量 Wiki 维护。数据为 4 篇 Markdown + 演示 PDF（dpr.pdf）的临时测试项目，命令：

```sh
.venv/bin/python scripts/innovation_check.py --base http://127.0.0.1:8011
```

### P1 证据身份与条件覆盖融合检索

| 编号 | 用例 | 操作/检查点 | 预期结果 | 结果 |
|---|---|---|---|---|
| INNO-01 | 证据身份稳定 | 同一 query 连续两次 evidence 检索，比较 evidence_id 集合 | 两次结果 evidence_id 完全一致 | 通过 |
| INNO-02 | 证据身份绑定原文 | 检查 evidence_id 六段结构：`doc_id:doc_sha256:page:char_start:char_end:text_sha256` | 格式完整，且 document_sha256 与响应字段一致 | 通过 |
| INNO-03 | 结果内身份唯一 | 检查返回 results 的 evidence_id | 无重复 | 通过 |
| INNO-04 | 同源归并统计一致 | 比对 duplicate_ratio 与 `1 - pool_size / candidate_count_before_budget` | 偏差 < 0.001 | 通过 |
| INNO-05 | 同页不同跨度独立身份 | 在 dpr.pdf 的 fixed 分块结果中找同一 (doc,page) 多块 | 跨度不同则 evidence_id 不同，不做合并 | 通过 |
| INNO-06 | 条件槽位抽取 | query 含 zero-shot / recall，检查 `evidence_trace.requirements` | 生成 `condition:zero-shot`、`condition:recall` 槽位，kind=condition，weight=1.25 | 通过 |
| INNO-07 | 问题主题槽位 | 检查 requirements 中 question 槽位 | kind=topic，weight=1.0 | 通过 |
| INNO-08 | 条件匹配可回查原文 | 条件分 > 0 的结果对照其正文 | 正文确实包含对应条件短语 | 通过 |
| INNO-09 | 无 LLM 查询规范化回退 | 中文问题 + query_mode=auto | query_normalization.mode=rules、fallback=true，effective_query=original_query | 通过 |
| INNO-10 | token 预算约束 | 检查 token_budget、estimated_tokens 与各结果之和 | budget=550×k，估计 token ≤ budget，求和一致 | 通过 |
| INNO-11 | 覆盖追踪一致性 | 用返回结果 requirement_scores 重算 final_coverage | 与 evidence_trace.final_coverage 完全一致 | 通过 |
| INNO-12 | 集合选择覆盖多篇文献 | k=10 结果的 document_id 集合 | ≥ 2 篇文献 | 通过 |
| INNO-13 | 图扩展范围受约束 | 检查 graph_scope.exploratory、document_ids、edges | exploratory=true；document_ids 均为项目文献；扩展时 edges 非空 | 通过 |
| INNO-14 | 图扩展记录路径与分数 | 检查 document_paths、graph_path、graph_score | 扩展文档有非空路径，结果携带图分数 | 通过 |
| INNO-15 | Wiki 作为检索种子 | 审核通过的证据提案建立 Wiki 后检索其唯一标记 | wiki_results 命中该页面 | 通过 |
| INNO-16 | Wiki 节点进入图扩展种子 | 同上检索的 graph_scope.seed_ids | 包含该 Wiki 的 node_id | 通过 |
| INNO-17 | 锚点证据提升为原文候选 | 检查结果 linked_anchor_id / graph_score | 锚点关联的原文块进入候选（linked_anchor_id 或 graph_score > 0） | 通过 |

说明：INNO-11 另有观测项——该 query 下覆盖选择前后总覆盖均为 2.8571（初始 top-k 已覆盖全部需求槽位，无提升空间），故不作为通过判据。

### P2 条件约束下的跨论文结论比较

| 编号 | 用例 | 操作/检查点 | 预期结果 | 结果 |
|---|---|---|---|---|
| INNO-18 | 条件相同且立场相同 | POST /claims/compare，两侧条件一致、polarity=support | applicability=comparable，relation=consistent | 通过 |
| INNO-19 | 条件相同但立场相反 | 两侧条件一致、support vs refute | applicability=comparable，relation=conflict | 通过 |
| INNO-20 | 条件不同不判冲突 | dataset 不同 + 立场相反 | applicability=different，relation=unknown | 通过 |
| INNO-21 | 指标别名归一 | metric="Mean Reciprocal Rank" vs "MRR" | 该字段 status=same | 通过 |
| INNO-22 | 未知条件不建立可比性 | split="unknown" | normalized 为空串，status=unknown，applicability=unknown，relation=unknown | 通过 |
| INNO-26 | 缺少立场不推断关系 | 两侧均无 polarity | applicability=comparable，relation=unknown | 通过 |

### P3 可溯源的版本感知增量 Wiki 维护

| 编号 | 用例 | 操作/检查点 | 预期结果 | 结果 |
|---|---|---|---|---|
| INNO-23 | 接受提案记录依赖 | 接受证据提案 | 200，Wiki 修订递增（≥2） | 通过 |
| INNO-24 | 依赖项带锚点且 valid | GET /wiki/pages/{id} 的 evidence_dependencies | 非空，status=valid，含 anchor_id | 通过 |
| INNO-25 | 带锚点关系进入图谱 | GET /graph 中查找 anchor_id 对应边 | 存在该关系 | 通过 |
| INNO-27 | 删除源文献后依赖失效 | 删除锚点所在文献 → 查 Wiki 页面 | 依赖 status=stale；Wiki 正文与修订保留 | 通过 |
| INNO-28 | 修订历史保留 | GET /wiki/pages/{id}/revisions | 修订数 ≥ 2 且未丢失 | 通过 |
| INNO-29 | 失效内容退出 Wiki 检索 | 用提案标记词做 wiki 检索 | 不再命中该页面 | 通过 |
| INNO-30 | 失效锚点关系退出图谱 | GET /graph 查找原锚点边 | 不再返回该边 | 通过 |
| INNO-31 | 失效后仍可编辑 | 以当前 revision 手工 PATCH Wiki | 200，revision 增加 | 通过 |

### 本轮未覆盖的创新点相关项

| 项目 | 原因 |
|---|---|
| 强语义基线（BGE-small 稠密向量 + BGE-reranker，semantic / evidence_semantic） | 本地未安装 `onnxruntime`/`tokenizers` 与模型权重，接口正确返回 409 semantic_unavailable（SRCH-07/08） |
| LLM 查询规范化与条件抽取（DeepSeek） | 未配置 LLM_BASE_URL/LLM_MODEL，已验证规则回退（INNO-09）与模型缺失提示（JOB-01、ANS-18、WIKI 相关） |
| 消融方法对比（no_wiki/no_graph/no_coverage/no_identity 等） | 属 `experiments/v3_pilot.py` 开发集评测，需要 39 篇扩展语料与语义模型，不在功能测试范围 |

## 15. 边界与异常用例（EDGE）

本轮脚本 `scripts/edge_security_check.py` 执行，测试数据为临时测试项目（4 篇 Markdown + docx/pptx/html/txt + 异常文件）。复现命令见文首。

| 编号 | 用例 | 操作/检查点 | 预期结果 | 结果 |
|---|---|---|---|---|
| EDGE-01 | 空项目检索 | 0 篇文献项目 POST /search | 200，results 为空 | 通过 |
| EDGE-02 | 空项目问答 | 0 篇文献项目 POST /answers | 200，status=insufficient_evidence，无引用 | 通过 |
| EDGE-03 | 空项目综述/趋势 | POST /reviews、GET /trends | 422，insufficient_documents | 通过 |
| EDGE-04 | 空项目图谱/洞察/状态 | GET /graph、/knowledge/insights、/knowledge/status | 200，节点/年度/计数均为空 | 通过 |
| EDGE-05 | 空项目 Wiki | GET /wiki/pages、/wiki/export、/wiki/lint | 列表 []、导出合法 ZIP、lint 空 | 通过 |
| EDGE-06 | 项目名超长 | POST /projects name 长度 81 | 422 | 通过 |
| EDGE-07 | 文献标题超长 | PATCH /documents title 长度 301 | 422 | 通过 |
| EDGE-08 | 主张长度边界 | 比较 claim 长度 2 / 501 | 均 422 | 通过 |
| EDGE-09 | 标签数量超限 | 提交 21 个 tags | 422 | 通过 |
| EDGE-10 | 单次上传文件数超限 | 一次上传 31 个文件 | 413，too_many_files | 通过 |
| EDGE-11 | 单文件大小超限 | 上传 26MB 文件（上限 25MB） | 413，file_too_large | 通过 |
| EDGE-12 | DOCX 导入 | 上传最小 docx | indexed，location_unit=section，chunks>0 | 通过 |
| EDGE-13 | PPTX 导入 | 上传最小 pptx | indexed，location_unit=slide，chunks>0 | 通过 |
| EDGE-14 | HTML 导入 | 上传 html | indexed，location_unit=section | 通过 |
| EDGE-15 | TXT 导入 | 上传 txt | indexed，location_unit=section | 通过 |
| EDGE-16 | 无文本 PDF | 上传空白页 PDF | status=failed，error_code=no_text | 通过 |
| EDGE-17 | 损坏 PDF | 上传 %PDF 头但结构损坏的文件 | status=failed，error_code 为 invalid_pdf/parse_failed | 通过 |
| EDGE-18 | 删除文档后证据快照 | 提问产生引用→删除该文献→GET /evidence/{id} 并检索哨兵词 | 证据 200，document_available=false，verified=false；检索不再出现该文献 | 通过 |
| EDGE-19 | 不存在的文档 | GET /documents/999999 | 404 | 通过 |
| EDGE-20 | 不存在的比较记录 | GET /comparisons/999999 | 404 | 通过 |
| EDGE-21 | 不存在的综述记录 | GET /reviews/999999 | 404 | 通过 |
| EDGE-22 | 不存在的 Wiki 页面 | GET /wiki/pages/999999 | 404 | 通过 |
| EDGE-23 | 不存在的索引任务 | GET /tasks/999999 | 404 | 通过 |
| EDGE-24 | 同一 Wiki 修订并发编辑 | owner 与 editor 基于同一 base_revision 先后 PATCH | 先到 200，后到 409 | 通过 |
| EDGE-25 | 同一综述修订并发保存 | owner 与 editor 基于同一 base_revision 先后 PUT draft | 先到 200，后到 409 | 通过 |
| EDGE-26 | 笔记正文超长 | POST notes body 长度 20001 | 422 | 通过 |
| EDGE-27 | 伪造 token | 任意字符串作 Bearer token 访问 /auth/me | 401 | 通过 |
| EDGE-28 | 中文/emoji 标签 | PATCH tags=["检索增强", "🚀 向量"] | 200，原样保存返回 | 通过 |
| EDGE-29 | 空白 Markdown | 上传仅含空白的 md | status=failed，error_code=no_text | 通过 |
| EDGE-30 | 重复删除已删除文档 | 对已删除文档再次 DELETE | 404 | 通过 |

## 16. 权限矩阵用例（PERM）

角色：owner（项目创建者）、editor（POST /members 添加）、viewer（只读成员）、admin（内置演示账号 role=admin）、outsider（非成员）。

| 编号 | 用例 | 操作/检查点 | 预期结果 | 结果 |
|---|---|---|---|---|
| PERM-01 | editor 上传文档 | editor POST /documents | 202 接受 | 通过 |
| PERM-02 | editor 提问 | editor POST /answers | 200，返回合法状态 | 通过 |
| PERM-03 | editor 观点比较 | editor POST /comparisons | 200 | 通过 |
| PERM-04 | editor 生成综述 | editor POST /reviews | 200 | 通过 |
| PERM-05 | editor Wiki 创建与编辑 | editor POST /wiki/pages、PATCH | 201 + 200 | 通过 |
| PERM-06 | editor 修改项目设置 | editor PATCH /projects/{id} | 403 | 通过 |
| PERM-07 | editor 删除项目 | editor DELETE /projects/{id} | 403 | 通过 |
| PERM-08 | editor 添加成员 | editor POST /members | 403 | 通过 |
| PERM-09 | 角色变更生效 | owner 将 viewer 改为 editor 后其上传文档 | 成员角色=editor，上传 202 | 通过 |
| PERM-10 | admin 跨项目访问 | 演示 admin 账号 GET 非成员项目 | 200，my_role=owner | 通过 |
| PERM-11 | viewer 个人笔记 | viewer POST /reader/{doc}/notes | 201，仅自己可见 | 通过 |
| PERM-12 | viewer 删除文档 | viewer DELETE /documents/{id} | 403 | 通过 |
| PERM-13 | viewer 编辑已有 Wiki | viewer PATCH /wiki/pages/{id} | 403 | 通过 |
| PERM-14 | 非成员读取文献 | outsider GET 文档详情/页面/原文件 | 均 404 | 通过 |
| PERM-15 | 非成员创建笔记 | outsider POST /reader/{doc}/notes | 404 | 通过 |

## 17. 安全用例（SEC）

| 编号 | 用例 | 操作/检查点 | 预期结果 | 结果 |
|---|---|---|---|---|
| SEC-01 | SQL 注入登录 | email=`' OR '1'='1` 登录 | 401 | 通过 |
| SEC-02 | 检索 SQL 注入 | query=`' OR 1=1 --` 走 bm25 检索 | 200，不报 500，结果仅属于本项目 | 通过 |
| SEC-03 | Wiki SQL 注入 | q / wiki 检索使用注入字符串 | 200，正常处理 | 通过 |
| SEC-04 | XSS 载荷存储 | Wiki 正文写入 `<script>`/`onerror` 载荷后回读 | 原样作为文本存储（前端另有 DOMPurify 净化） | 通过 |
| SEC-05 | 上传文件安全响应头 | 下载上传的 HTML，检查响应头 | Content-Security-Policy 含 sandbox；X-Content-Type-Options=nosniff | 通过 |
| SEC-06 | 错误信息泄露 | 触发 404/422/415 响应检查正文 | 不含 traceback、sqlite3、本机路径、.py 文件名 | 通过 |
| SEC-07 | 畸形 JSON 请求体 | POST /projects 发送非法 JSON | 4xx，非 500 | 通过 |
| SEC-08 | 超长查询字符串 | query 长度 501 | 422 | 通过 |
| SEC-09 | 未认证访问文件/导出 | 无 token 请求 /documents/{id}/file、/wiki/export | 均 401 | 通过 |
| SEC-10 | 跨项目 IDOR（回答/证据） | outsider 在自己项目路径下访问他人项目 message_id / evidence_id | 均 404 | 通过 |
| SEC-11 | 跨项目 IDOR（Wiki） | outsider 在自己项目路径下访问他人项目 Wiki 页面 ID | 404 | 通过 |
