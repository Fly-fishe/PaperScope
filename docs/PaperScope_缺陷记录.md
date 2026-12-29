# PaperScope 缺陷记录

| 项目 | 内容 |
|---|---|
| 记录日期 | 2026-12-29 |
| 被测分支 | `fix/project-delete-citations`（基于 `codex/paperscope-knowledge-graph` @ `667cb9b`） |
| 测试环境 | macOS，Python 3.14，SQLite（开启外键约束），服务 http://127.0.0.1:8011 |
| 测试数据 | 演示项目「检索增强生成（RAG）文献库」14 篇 / 219 页，及功能测试临时项目 |

严重级别：**S1 致命**（系统不可用/数据损坏）、**S2 严重**（核心功能不可用）、**S3 一般**（非核心功能异常）、**S4 轻微**（体验/文案）。
优先级：**P1 高**、**P2 中**、**P3 低**。

## 缺陷总览

| 缺陷编号 | 标题 | 模块 | 严重级别 | 优先级 | 状态 | 发现日期 | 修复提交 |
|---|---|---|---|---|---|---|---|
| BUG-001 | 删除含问答记录的项目返回 500（外键约束失败） | backend / 项目 API | S2 严重 | P1 高 | 已关闭 | 2026-12-29 | `709f476` |
| BUG-002 | 删除含引用回答的会话返回 500（外键约束失败） | backend / 问答 API | S2 严重 | P1 高 | 已关闭 | 2026-12-29 | `136e59f` |
| BUG-003 | 综述页在 390px 窄屏下横向溢出 | frontend / 综述页 | S3 一般 | P2 中 | 已关闭 | 2026-12-29 | `43c3f2c` |
| BUG-004 | 删除项目未清理语义索引缓存，项目 ID 复用后误报 semantic=true | backend / 语义检索 | S3 一般 | P2 中 | 已关闭 | 2026-12-29 | `3f054ac` |
| BUG-005 | 下拉控件缺少可访问名称、问答页缺少 h1/h2 标题 | frontend / 无障碍 | S4 轻微 | P3 低 | 已关闭 | 2026-12-29 | `43c3f2c` |
| BUG-006 | 浅色主题多处文本对比度不满足 WCAG AA | frontend / 无障碍 | S4 轻微 | P3 低 | 已关闭 | 2026-12-29 | `43c3f2c` |
| BUG-007 | 阅读器桌面端无法上下滚动（内容被裁切） | frontend / 阅读器 | S2 严重 | P1 高 | 已关闭 | 2026-12-29 | `246f1e9` |

---

## BUG-001 删除含问答记录的项目返回 500

| 字段 | 内容 |
|---|---|
| 缺陷编号 | BUG-001 |
| 标题 | 删除含问答记录的项目返回 500（sqlite3.IntegrityError: FOREIGN KEY constraint failed） |
| 严重级别 | S2 严重 |
| 优先级 | P1 高 |
| 缺陷类型 | 功能缺陷 / 数据删除失败 |
| 发现阶段 | 系统功能测试（人工功能验证） |
| 复现概率 | 必现（100%） |
| 影响模块 | `backend/app/api/projects.py` → `DELETE /api/v1/projects/{project_id}` |
| 引入版本 | 初始导入 `14f8250`（`main` 分支已存在，非本分支引入） |
| 修复提交 | `709f476`（fix/project-delete-citations） |
| 关联用例 | PROJ-14、pytest `test_delete_project_removes_citations_and_knowledge` |
| 状态 | 已关闭（修复并回归通过） |

### 前置条件

1. 已登录的演示账号（`demo@example.com` / `demo12345`）。
2. 项目内已完成至少一次产生引用的问答（项目中存在 `messages`、`evidence`、`citations` 记录）。

### 复现步骤

1. `POST /api/v1/projects/demo` 导入演示文献，等待 14 篇索引完成。
2. `POST /api/v1/projects/{id}/answers`，提问 "Does adding more retrieved documents always improve language model performance?"，返回 `answered` 与 4 条引用。
3. `DELETE /api/v1/projects/{id}`。

### 实际结果

- 接口返回 HTTP 500，错误体 `{"error": {"code": "internal_error", ...}}`。
- 服务端日志定位到 `backend/app/api/projects.py` `delete_project`：

```text
sqlite3.IntegrityError: FOREIGN KEY constraint failed
  File ".../backend/app/api/projects.py", line 112, in delete_project
    conn.execute("DELETE FROM evidence WHERE project_id = ?", (project_id,))
```

- 项目未能删除，再次查询项目仍返回 200。

### 预期结果

- 返回 200 `{"ok": true}`。
- 项目及其关联数据（文献、分块、问答、证据、引用、图谱、Wiki、成员）一并删除；随后 `GET /api/v1/projects/{id}` 返回 404。

### 影响范围

- 所有已经产生过问答引用的项目均无法删除，包括演示项目、用户真实项目。
- 未产生引用的空项目可以正常删除，因此问题在演示流程走完后才暴露。

### 根因分析

1. 表结构 `001_init.sql` 中 `citations.evidence_id INTEGER NOT NULL REFERENCES evidence(id)` 无 `ON DELETE CASCADE`，而 `evidence.message_id REFERENCES messages(id) ON DELETE CASCADE` 有级联。
2. `delete_project` 删除顺序为 `chunks_fts → chunks → evidence → projects`，删除 `evidence` 时 `citations` 仍有行引用这些 `evidence.id`。
3. SQLite 连接开启了 `PRAGMA foreign_keys = ON`，外键约束检查阻止删除并抛出 `IntegrityError`。
4. `projects` 删除原本依赖 `ON DELETE CASCADE` 清理 `conversations → messages → citations`，但在那之前手工删除 `evidence` 已经触发约束失败。

### 修复方案

在删除 `evidence` 之前，先删除该项目对应的 `citations`（证据属于该项目，或消息属于该项目），随后再执行原有删除顺序。改动位于 `backend/app/api/projects.py`：

```python
conn.execute(
    "DELETE FROM citations WHERE evidence_id IN (SELECT id FROM evidence WHERE project_id = ?) "
    "OR message_id IN (SELECT id FROM messages WHERE project_id = ?)",
    (project_id, project_id),
)
```

未修改表结构（避免对历史数据库做迁移）；删除顺序显式保证满足外键依赖。

### 回归验证

| 验证项 | 内容 | 结果 |
|---|---|---|
| 单元/接口测试 | 新增 `test_delete_project_removes_citations_and_knowledge`：上传 4 篇文档→问答产生引用→访问图谱→删除项目 | 通过 |
| 接口回归 | `scripts/functional_check.py` PROJ-14：删除含问答引用/图谱/Wiki 的完整测试项目，返回 200，随后查询 404 | 通过 |
| 真机验证 | 在演示库导入 FLARE 论文，提问得到 4 条引用后删除项目：返回 200，再查询 404 | 通过 |
| 全量测试 | `pytest backend/tests` 32 passed | 通过 |

### 预防措施

- 新增任何引用 `evidence(id)` 的表时，必须显式声明 `ON DELETE CASCADE` 或在删除路径中先清理子表。
- 所有"删除"接口统一走一份依赖清理顺序清单，并配套回归用例（至少覆盖：有问答引用的项目/会话）。
- 后续可评估通过迁移为 `citations.evidence_id` 增加 `ON DELETE CASCADE`，彻底消除顺序依赖。

---

## BUG-002 删除含引用回答的会话返回 500

| 字段 | 内容 |
|---|---|
| 缺陷编号 | BUG-002 |
| 标题 | 删除含引用回答的会话返回 500（sqlite3.IntegrityError: FOREIGN KEY constraint failed） |
| 严重级别 | S2 严重 |
| 优先级 | P1 高 |
| 缺陷类型 | 功能缺陷 / 数据删除失败 |
| 发现阶段 | 系统功能测试（测试用例执行，ANS-20） |
| 复现概率 | 必现（100%） |
| 影响模块 | `backend/app/api/analysis.py` → `DELETE /api/v1/projects/{project_id}/conversations/{conversation_id}` |
| 引入版本 | 初始导入 `14f8250`（`main` 分支已存在，非本分支引入） |
| 修复提交 | `136e59f`（fix/project-delete-citations） |
| 关联用例 | ANS-20、pytest `test_delete_conversation_with_citations` |
| 状态 | 已关闭（修复并回归通过） |

### 前置条件

1. 已登录的编辑者/所有者账号。
2. 项目（如演示项目）已索引文献，且目标会话中存在已 `answered` 的回答（带 `citations`）。

### 复现步骤

1. 在演示项目中 `POST /api/v1/projects/{id}/answers` 提问，得到带引用的回答（例如 4 条引用），获得 `conversation_id`。
2. `DELETE /api/v1/projects/{id}/conversations/{conversation_id}`。

### 实际结果

- 接口返回 HTTP 500。
- 服务端日志：

```text
sqlite3.IntegrityError: FOREIGN KEY constraint failed
  File ".../backend/app/api/analysis.py", line 207, in delete_conversation
    conn.execute("DELETE FROM evidence WHERE message_id IN (SELECT id FROM messages WHERE conversation_id = ?)", (conversation_id,))
```

- 会话及消息未被删除，再次 `GET /conversations/{conversation_id}` 仍返回 200。

### 预期结果

- 返回 200 `{"ok": true}`。
- 会话、消息、证据与引用一并删除；随后 `GET /conversations/{conversation_id}` 返回 404。

### 影响范围

- 用户无法删除任何包含已回答问题的会话（演示问答流程后删除会话即失败）。
- 仅包含未引用回答（如 `insufficient_evidence`）或无回答的会话可以删除。

### 根因分析

与 BUG-001 同一根因：`citations.evidence_id` 引用 `evidence(id)` 且无级联删除。`delete_conversation` 先删除该会话消息对应的 `evidence`，但 `citations` 仍引用这些证据；随后删除 `conversations` 时虽然 `messages → citations` 有级联，但删除顺序已在前一步失败。

### 修复方案

在删除 `evidence` 之前先删除该会话消息对应的 `citations`。改动位于 `backend/app/api/analysis.py`：

```python
conn.execute("DELETE FROM citations WHERE message_id IN (SELECT id FROM messages WHERE conversation_id = ?)",
             (conversation_id,))
conn.execute("DELETE FROM evidence WHERE message_id IN (SELECT id FROM messages WHERE conversation_id = ?)", (conversation_id,))
```

### 回归验证

| 验证项 | 内容 | 结果 |
|---|---|---|
| 单元/接口测试 | 新增 `test_delete_conversation_with_citations`：上传文档→问答产生引用→删除会话→查询 404 | 通过 |
| 接口回归 | `scripts/functional_check.py` ANS-20：删除带引用的会话返回 200，随后 404 | 通过 |
| 全量测试 | `pytest backend/tests` 32 passed；`scripts/functional_check.py` 158/158 通过 | 通过 |

### 预防措施

- 与 BUG-001 合并治理：清理所有删除 `evidence` 的路径（`grep "DELETE FROM evidence"` 仅剩 `projects.py` 与 `analysis.py` 两处，均已修复）。
- 为每个删除入口补充"存在引用记录"的回归用例。
- 后续可评估在数据库层统一增加 `ON DELETE CASCADE`，避免依赖删除顺序。

---

## BUG-003 综述页在 390px 窄屏下横向溢出

| 字段 | 内容 |
|---|---|
| 缺陷编号 | BUG-003 |
| 标题 | 综述页在 390px 窄屏下横向溢出（document.scrollWidth=460 > 390） |
| 严重级别 | S3 一般 |
| 优先级 | P2 中 |
| 缺陷类型 | 界面缺陷 / 响应式布局 |
| 发现阶段 | 浏览器 UI 自动化验收（UI-20c 390px 窄屏巡检） |
| 复现概率 | 必现（100%，390px 视口） |
| 影响模块 | `frontend/src/views/ReviewView.vue`（综述/趋势页 `.review-editor-grid`） |
| 修复提交 | `43c3f2c`（换行符规范化 `41b77a1`） |
| 关联用例 | UI-20c、A11Y-07 |
| 状态 | 已关闭（修复并回归通过） |

### 前置条件

1. 演示账号登录，进入演示项目 id=1 的综述页 `/projects/1/review`。
2. 浏览器视口宽度设置为 390px。

### 复现步骤

1. 打开 `/projects/1/review`。
2. 执行 `document.documentElement.scrollWidth` 与 `window.innerWidth` 对比。
3. 在页面中横向滚动。

### 实际结果

- `scrollWidth=460`，`innerWidth=390`，页面出现约 70px 横向溢出。
- 其余 11 个主要页面在 390px 下均无溢出，仅综述页异常。

### 预期结果

- 所有页面在 390px 与 768px 宽度下 `scrollWidth <= innerWidth`，无横向滚动条，主要操作可达。

### 影响范围

- 移动端/窄窗口访问综述页时，右侧来源栏与正文被裁切或需要横向滚动。

### 根因分析

1. `.review-editor-grid` 中直接子项的 `min-width` 默认为 `auto`，含长 URL/长标识符的 Markdown 正文与右侧来源栏会把网格轨道撑宽。
2. 窄屏媒体查询将列改为单列 `1fr` 后，子项仍按最小内容宽度撑开容器。
3. `.review-sources` 缺少 `min-width: 0`，无法收缩。

### 修复方案

- 为 `.review-editor-grid > *` 和 `.review-sources` 增加 `min-width: 0`。
- 为正文 Markdown 增加 `overflow-wrap: anywhere`。
- 窄屏媒体查询使用 `grid-template-columns: minmax(0, 1fr)`，来源栏改为顶部堆叠。

### 回归验证

- `tests/e2e/ui_acceptance_flow.py` UI-20c：12 个页面在 390px 下无横向溢出，20/20 通过。
- `tests/e2e/accessibility_flow.py` A11Y-07：10 个页面在 390px 与 768px 下无横向溢出，9/9 通过。

### 预防措施

- 新增页面使用 `minmax(0, 1fr)` 与 `min-width: 0` 约束网格子项。
- 将 390px/768px 响应式巡检纳入 UI 验收脚本。

---

## BUG-004 删除项目未清理语义索引缓存，项目 ID 复用后误报 semantic=true

| 字段 | 内容 |
|---|---|
| 缺陷编号 | BUG-004 |
| 标题 | 删除项目后遗留 semantic-*.npz，新项目复用项目 ID 时状态误报 semantic=true 且检索报过期 |
| 严重级别 | S3 一般 |
| 优先级 | P2 中 |
| 缺陷类型 | 功能缺陷 / 缓存清理遗漏 |
| 发现阶段 | 语义基线专项验证与 LLM 模式功能回归 |
| 复现概率 | 必现（删除含语义索引的项目后新建项目并复用 ID） |
| 影响模块 | `backend/app/api/projects.py` → `DELETE /api/v1/projects/{project_id}` |
| 修复提交 | `3f054ac` |
| 关联用例 | pytest `test_delete_project_removes_citations_and_knowledge`、SEM-01..12、KG-20 |
| 状态 | 已关闭（修复并回归通过） |

### 前置条件

1. 为某项目执行 `scripts/build_semantic_index.py --project <id>` 生成语义索引文件 `data/dev_v2/vectors/semantic-<id>-structural.npz`。
2. 删除该项目（项目 ID 为当前最大 ID 时，SQLite 后续新建项目会复用该 ID）。

### 复现步骤

1. 为项目构建语义索引，确认 `/knowledge/status` 返回 `semantic=true`。
2. `DELETE /api/v1/projects/{id}` 删除项目。
3. 新建项目，使其获得与已删除项目相同的 ID。
4. 查询 `GET /api/v1/projects/{new_id}/knowledge/status`。
5. `POST /api/v1/projects/{new_id}/search {"method":"semantic"}`。

### 实际结果

- `data/dev_v2/vectors/` 中遗留 `semantic-<id>-structural.npz`。
- 新项目 `/knowledge/status` 返回 `semantic=true`（实际没有可用语义索引）。
- `POST /search method=semantic` 返回 409 `semantic_unavailable`（提示索引已过期），与状态字段矛盾。

### 预期结果

- 删除项目时同时清理该项目的 `project-*.npz` 与 `semantic-*.npz`。
- 新建项目未构建语义索引时状态应返回 `semantic=false`。

### 影响范围

- 磁盘残留孤儿向量文件；项目 ID 复用后状态错误，前端可能展示语义检索入口但请求失败。

### 根因分析

1. `delete_project` 只删除 `project-{id}-{strategy}.npz`，未删除 `semantic-{id}-{strategy}.npz`。
2. 语义索引可用性判断仅检查文件是否存在（`available()`），未校验项目归属/指纹。
3. SQLite 主键未开启 AUTOINCREMENT，删除最大 ID 后新项目复用同一 ID，命中遗留文件名。

### 修复方案

- 在 `delete_project` 中同时删除 `semantic-{project_id}-{strategy}.npz`（`fixed`、`structural` 两种策略）。
- 在 `test_delete_project_removes_citations_and_knowledge` 中预置 semantic 缓存文件并断言删除后不存在。

### 回归验证

- `pytest backend/tests -q`：32 passed。
- `scripts/functional_check.py`：158/158 通过；`scripts/semantic_check.py`：12/12 通过。
- 手工复测：删除含语义索引项目后新建项目，`semantic=false`，不遗留文件。

### 预防措施

- 删除项目时统一清理所有项目级派生文件；后续新增缓存文件命名须纳入删除逻辑。
- 语义索引状态可进一步校验指纹，避免孤儿文件被误判。

---

## BUG-005 下拉控件缺少可访问名称、问答页缺少 h1/h2 标题

| 字段 | 内容 |
|---|---|
| 缺陷编号 | BUG-005 |
| 标题 | 12 个 el-select 组合框无可访问名称；问答案例页无 h1/h2 主标题 |
| 严重级别 | S4 轻微 |
| 优先级 | P3 低 |
| 缺陷类型 | 无障碍缺陷（WCAG 2.1 AA / 语义结构） |
| 发现阶段 | 浏览器可访问性自动化巡检（A11Y-02、A11Y-06） |
| 影响模块 | LibraryView / SearchView / AskView / CompareView / ReviewView / EvaluationView |
| 修复提交 | `43c3f2c` |
| 关联用例 | A11Y-01..A11Y-08 |
| 状态 | 已关闭（修复并回归通过） |

### 复现步骤

1. 使用 Playwright 打开登录后 10 个主要页面。
2. 统计可见的 `input/textarea/select` 控件，检查 `aria-label`、`aria-labelledby`、`title`、关联 `label` 或 `placeholder`。
3. 统计可见 `h1/h2` 标题。

### 实际结果

- 文献库 4 个筛选/元数据下拉、检索页 1 个、问答页 3 个、比较页 2 个、综述页 1 个、评测页 1 个，共 12 个 `el-select` 内部 `combobox` 输入框无可访问名称（Element Plus 占位符不写入 input 的 `placeholder` 属性）。
- 问答页主标题使用 `<h3>`，页面没有 `h1/h2`。

### 预期结果

- 每个可见表单控件都有可计算的 `aria-label` 或关联标签。
- 每个页面至少有一个 `h1` 或 `h2` 标题，`document.title` 非空。

### 影响范围

- 屏幕阅读器用户无法区分多个下拉选择器；键盘/读屏按标题跳转时问答案例页缺失主标题。

### 根因分析

- Element Plus `el-select` 的可访问名称需通过 `aria-label`（`ariaLabel` prop）提供；原模板只设置占位符。
- 问答页欢迎区域使用了 `h3`，与其它页面 `h2` 的标题层级不一致。

### 修复方案

- 为 6 个页面共 12 个 `el-select` 添加明确的 `aria-label`（如“文献范围”“回答引擎”“检索方法”等）。
- 问答页欢迎标题改为 `h2` 并补充局部样式。

### 回归验证

- `tests/e2e/accessibility_flow.py`：A11Y-01/02/03/04/06 全部通过，9/9 通过。

### 预防措施

- 新增 `el-select` / 自定义表单控件时补 `aria-label`；在 UI 验收脚本中保留可访问名称审计。

---

## BUG-006 浅色主题多处文本对比度不满足 WCAG AA

| 字段 | 内容 |
|---|---|
| 缺陷编号 | BUG-006 |
| 标题 | 浅色主题 55 处文本对比度低于 WCAG AA（最低 1.62） |
| 严重级别 | S4 轻微 |
| 优先级 | P3 低 |
| 缺陷类型 | 无障碍缺陷（文本对比度） |
| 发现阶段 | 浏览器可访问性自动化巡检（A11Y-05） |
| 影响模块 | `frontend/src/style.css` 及 Element Plus 浅色主题变量 |
| 修复提交 | `43c3f2c` |
| 关联用例 | A11Y-05 |
| 状态 | 已关闭（修复并回归通过） |

### 复现步骤

1. 使用 Playwright 在 1440×900 下访问登录后的 10 个主要页面。
2. 遍历页面可见文本节点，计算 `color` 与最近不透明背景色的 WCAG 对比度。
3. 对普通文字按 4.5:1、大号文字按 3.0:1 统计不达标项（禁用控件按 WCAG 豁免）。

### 实际结果

- 首轮巡检共 55 处不达标，最低 1.62：Element Plus 成功标签 `#67c23a` / `#f0f9eb` = 2.08，占位符 `#a8abb2` = 2.30，表格表头 `#909399` = 3.08，导航小标题 `#8496a0` / `#eef3f4` = 2.74，图谱类型标签 `#40d9b2` = 1.62 等。
- 第一轮修复后降为 29 处，仍涉及侧栏小字、图谱工具栏、Wiki 辅助文字等。

### 预期结果

- 全部可见文本（禁用控件除外）满足 WCAG AA 对比度要求。

### 影响范围

- 低视力用户、强光环境阅读困难；状态标签与辅助说明可读性差。

### 根因分析

- Element Plus 默认浅色标签/占位符/表头文字颜色对比度不足。
- 自定义浅色主题中 `--muted`、导航小标题、图谱/Wiki 辅助文字使用偏亮灰色。
- 图谱类型标签用节点填充色作为文字色，导致浅色（如 `#40d9b2`）落在浅底上。

### 修复方案

- 调整根 CSS 变量：`--muted`、`--el-color-success/warning/danger/info`、`--el-text-color-secondary`、`--el-text-color-placeholder`。
- 追加针对导航小标题、命令搜索框、图谱模式切换/提示、Wiki 辅助文字、标签/表头等的深色覆盖规则。
- 图谱类型药丸标签不再内联节点浅色作为文字色，改用满足对比度的固定文字色。

### 回归验证

- `tests/e2e/accessibility_flow.py`：A11Y-05 通过，首轮 55 处 → 29 处 → 0 处；9/9 通过。
- 目视检查演示项目主要页面，颜色层级保持可区分。

### 预防措施

- 新增颜色 token 时验证与浅色背景的对比度；保留自动巡检脚本。

---

## BUG-007 阅读器桌面端无法上下滚动（内容被裁切）

| 字段 | 内容 |
|---|---|
| 缺陷编号 | BUG-007 |
| 标题 | 桌面端阅读器无法上下滚动，PDF/正文超出一屏部分被裁切 |
| 严重级别 | S2 严重 |
| 优先级 | P1 高 |
| 缺陷类型 | 界面缺陷 / 滚动容器布局 |
| 发现阶段 | 人工使用阅读器读论文 |
| 复现概率 | 必现（桌面端 1440×900 等宽度） |
| 影响模块 | `frontend/src/style.css` 阅读器 `.reader-workbench` / `.reader-content` |
| 修复提交 | `246f1e9` |
| 关联用例 | UI-18（增加 PDF/文本模式滚动断言） |
| 状态 | 已关闭（修复并回归通过） |

### 前置条件

1. 演示账号登录演示项目，打开任意 PDF 阅读器页面 `/projects/1/reader/55`。
2. 浏览器视口为桌面尺寸（如 1440×900）。

### 复现步骤

1. 打开阅读器 PDF 模式，等待 PDF 渲染完成。
2. 将鼠标移到论文页面区域，使用滚轮/触控板上下滚动。
3. 切换到「原文文本」模式再次滚动。

### 实际结果

- 滚轮操作无效，`.reader-content` 的 `scrollTop` 始终为 0，页面窗口也只能滚动约 100px。
- 实测 `.reader-workbench` 高度 735px 且 `overflow:hidden`，但网格子项 `.reader-content` 被内容撑到 2205px（`clientHeight == scrollHeight`），超过 735px 的部分被外层裁掉，无法看到论文下半部分。
- 切换到文本模式同样无法滚动。

### 预期结果

- 桌面端 `.reader-content` 内部可上下滚动（PDF 与文本模式均可滚动到页尾），阅读控制栏保持吸顶。
- 窄屏（768px / 390px）下由页面自然滚动。

### 影响范围

- 所有桌面端用户无法完整阅读超过一屏的 PDF/文本页面，阅读器核心功能受损。

### 根因分析

1. `.reader-workbench` 设置了 `max-height: calc(100vh - 165px)` 与 `overflow: hidden`。
2. Grid 子项默认 `min-height: auto` 且行轨道为 `auto`，内容会把行高撑到 2205px，`.reader-content` 的 `overflow: auto` 永远不会产生内部滚动。
3. 外层 `overflow: hidden` 直接裁掉超出容器的部分，导致既不能内部滚也不能整页滚。

### 修复方案

- 为 `.reader-workbench` 设置明确高度 `height: calc(100vh - 190px)` 与 `grid-template-rows: minmax(0, 1fr)`，子项增加 `min-height: 0`，使三列各自在容器内滚动。
- 760px 以下（移动端）与 761–850px（单列堆叠）改为 `height: auto; overflow: visible` 的页面自然滚动，避免再次裁切。

### 回归验证

- 浏览器实测：1440×900 与 1024×768 滚轮可滚动（`reader-content.scrollTop` 473 / 355）；800px 与 390px 页面可滚动。
- `tests/e2e/ui_acceptance_flow.py` 的 UI-18 增加 PDF/文本模式滚动断言，全套 20/20 通过。
- `tests/e2e/accessibility_flow.py` A11Y-07 窄屏无溢出仍通过。

### 预防措施

- 对固定高度 + `overflow:hidden` 的 Grid 布局统一要求 `grid-template-rows: minmax(0,1fr)` 与子项 `min-height:0`。
- UI 验收增加阅读器滚动回归检查。


---

## 状态流转记录

| 日期 | BUG-001 | BUG-002 | BUG-003 | BUG-004 | BUG-005 | BUG-006 | BUG-007 |
|---|---|---|---|---|---|---|---|
| 2026-12-29 | 发现 → 定位根因 → 修复（`709f476`）→ 回归通过 → 关闭 | 发现（测试用例执行）→ 定位根因 → 修复（`136e59f`）→ 回归通过 → 关闭 | 发现（UI-20c）→ 修复（`43c3f2c`）→ 回归通过 → 关闭 | 发现（语义基线测试）→ 修复（`3f054ac`）→ 回归通过 → 关闭 | 发现（可访问性巡检）→ 修复（`43c3f2c`）→ 回归通过 → 关闭 | 发现（可访问性巡检）→ 修复（`43c3f2c`）→ 回归通过 → 关闭 | 发现（人工使用阅读器）→ 修复（`246f1e9`）→ 回归 UI-18 通过 → 关闭 |
| 2026-12-29 | 发现 → 定位根因 → 修复（`709f476`）→ 回归通过 → 关闭 | 发现（测试用例执行）→ 定位根因 → 修复（`136e59f`）→ 回归通过 → 关闭 | 发现（UI-20c）→ 修复（`43c3f2c`）→ 回归通过 → 关闭 | 发现（语义基线测试）→ 修复（`3f054ac`）→ 回归通过 → 关闭 | 发现（可访问性巡检）→ 修复（`43c3f2c`）→ 回归通过 → 关闭 | 发现（可访问性巡检）→ 修复（`43c3f2c`）→ 回归通过 → 关闭 |
