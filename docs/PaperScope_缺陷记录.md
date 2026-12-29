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
| BUG-001 | 删除含问答记录的项目返回 500（外键约束失败） | backend / 项目 API | S2 严重 | P1 高 | 已关闭 | 2026-12-29 | `7e6465a` |
| BUG-002 | 删除含引用回答的会话返回 500（外键约束失败） | backend / 问答 API | S2 严重 | P1 高 | 已关闭 | 2026-12-29 | `635118d` |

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
| 修复提交 | `7e6465a`（fix/project-delete-citations） |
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
| 修复提交 | `635118d`（fix/project-delete-citations） |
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

## 状态流转记录

| 日期 | BUG-001 | BUG-002 |
|---|---|---|
| 2026-12-29 | 发现 → 定位根因 → 修复（`7e6465a`）→ 回归通过 → 关闭 | 发现（测试用例执行）→ 定位根因 → 修复（`635118d`）→ 回归通过 → 关闭 |
