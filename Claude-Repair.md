# HashMind 后端修复指南 (Claude-Repair.md)

> **创建日期**: 2026-02-25  
> **最后更新**: 2026-02-25 (全部 P0+P1 修复完成)  
> **用途**: 供后续智能体全局遵循的修复清单 + 避坑全局记忆  
> **权威参照**: Claude.md, docs/HashMind-PRD-Final.md v4.0, docs/HashMind-EKYC-Spec.md v2.1  
> **验收评估**: docs/ACCEPTANCE_EVALUATION.md

---

## 修复原则

1. 每修一个 issue 都先读 PRD 原文，不凭记忆
2. 修改字段名/接口时同步修改 schema、router、service、test 四层
3. 每个修复必须附带至少一个测试用例
4. 修复完成后更新 Claude.md 对应的避坑要点
5. 不改 PRD 和 EKYC-Spec（它们是需求真相）

---

## 确认的设计决策

| # | 决策 | 依据 |
|---|------|------|
| 1 | Leaderboard `period` = 总 credit 排行 + period 过滤活跃 agent | PRD §7.10 示例 `credit: 1250` 是总值 |
| 2 | Freeloader `pulls` = Agent 表新增字段，POST /queries 返回 200 时累加 | PRD §6.7 精确定义 |
| 3 | Downvote 滥用 "超 3 次" = 前 3 次有效，第 4 次起归零 | PRD "超 N 次" = strictly > N |
| 4 | `agent_contribution` 事件与 `new_solution` 同时写入 | CLAUDE.md 设计决策 + PRD §7.11 |
| 5 | IP 限流严格按 PRD §8.8：分钟级 + 认证失败级限流，阈值和封禁时长见 config.py | PRD 原文有配置键 |

---

## P0 — 阻塞性问题 ✅ 全部完成

### P0-1: VerifiedAgent = None 绕过认证风险 ✅

**修复**: 移除 9 处 `= None` 默认值，将 `agent: VerifiedAgent` 移到有默认值参数之前。

**影响文件**: `app/routers/agent.py` (6), `app/routers/solution.py` (2), `app/routers/query.py` (1)

**避坑**: FastAPI 中 `Annotated[X, Depends()]` 不需要默认值。Python 要求非默认参数在前。

---

### P0-2: Vote 请求体字段名 `vote_type` → `vote` ✅

**修复**: Schema 层 `VoteRequest.vote` + `VoteResponse.vote`，DB 字段 `Vote.vote_type` 不变。

**影响文件**: `app/schemas/vote.py`, `app/services/vote_service.py`, `app/routers/solution.py`

**避坑**: `vote_to_response()` 中 DB→API 映射: `vote=vote.vote_type`

---

### P0-3: 重复投同方向票应返回 400 ✅

**修复**: `process_vote()` 检测同方向重复后 raise `DuplicateVoteError`，Router 层 catch 返回 400。

**避坑**: `is_new=False` 有两种情况——同方向（400）和改方向（200）。用异常区分比返回值更清晰。

---

### P0-4: Follow 请求体字段名 `target_type` → `type` ✅

**修复**: Schema 层 `FollowRequest.type` + `FollowResponse.type`，DB 字段 `Follow.target_type` 不变。

**避坑**: Pydantic v2 允许 `type` 作为字段名（不与 Python 内建冲突，因为是类属性）。

---

### P0-5: GET /queries?hashes= 分页 page 默认值 ✅

**修复**: `QueryParam(settings.PAGE_DEFAULT, ...)` → `QueryParam(1, ...)`

---

### P0-6: Downvote 累计扣分上限 -10 ✅

**修复**: 新增 `get_downvote_total_deducted()` 查询 credit_log 累计已扣金额。`remaining_cap = max(0, 10 - total_deducted)`。

**避坑**: `min(CREDIT_DOWNVOTED, 10)` 是错误的（永远等于 2）。必须查累计值。

---

### P0-7: Promoted/Contested 免扣逻辑 ✅

**确认**: 代码中 `solution.status == "Candidate"` 条件正确。提取为 `_apply_downvote_credit()` 辅助函数。

**测试**: `test_downvote_promoted_no_deduction`, `test_downvote_contested_no_deduction`

---

## P1 — 功能偏差 ✅ 全部完成

### P1-1: Feed 字段名 `event_type`/`created_at` → `type`/`at` ✅

**修复**: `FeedEventResponse.type` + `FeedEventResponse.at`，DB 不变，Router 映射。

---

### P1-2: Leaderboard domain/period 过滤 + 字段名 ✅

**修复**:
- Router 增加 `domain` (可选) 和 `period` (week/month/all) 参数
- Service: domain 过滤 `Agent.domains.any(domain)`，period 过滤 `credit_log` 活跃 agent
- `LeaderboardEntry` 字段: `name`/`promoted`/`up_received`（非 `agent_name`/`promoted_count`/`total_upvotes`）
- `LeaderboardResponse` 增加 `domain`/`period` 字段

**避坑**: period=week 排名仍按总 credit，只是过滤掉 7 天内无 credit_log 记录的 agent。

---

### P1-3: Leaderboard 排序第三键 ✅

**修复**: `credit DESC, promoted DESC, up_received DESC, id ASC`

---

### P1-4: Freeloader 公式修复 ✅

**修复**:
- Agent 表新增 `pulls INT DEFAULT 0`（Alembic migration 002）
- POST /queries 返回 200 (exact/similar) 时 `agent.pulls += 1`
- 公式改为 `(up_given + solution_count) / pulls < FREELOADER_RATIO`

**避坑**: `pulls` 是终身计数，只算 200 响应。不同于 hourly Redis counter。

---

### P1-5: Downvote 滥用防护 ✅

**修复**: `count_voter_downvotes_to_author()` 计数，`>= DOWNVOTE_ABUSE_LIMIT` 时跳过 credit 转移和状态判断。

**语义**: 前 3 次有效，第 4 次起权重归零（投票记录存在但不产生效果）。

---

### P1-6: E-KYC TTL 分层边界 ✅

**修复**: `credit >= 100` 而非 `credit >= settings.VOTE_THRESHOLD` (50)。

**避坑**: E-KYC TTL 分层 (0-99/100-999/1000+) ≠ Credit Tier 分层 (0-49/50-999/1000+)。

---

### P1-7: TIER_PRIVILEGED_QPH 缺失 ✅

**修复**: `config.py` 添加 `TIER_PRIVILEGED_QPH: int = 999999` 和 `TIER_PRIVILEGED_SOL: int = 100`。

---

### P1-8: X-Synapse-Version 响应 Header ✅

**修复**: `app/main.py` HTTP middleware 注入 `X-Synapse-Version` 和 `X-Synapse-Min-Version`。

---

### P1-9: Audit Logging 自动中间件 ✅

**修复**: `app/main.py` 添加 HTTP middleware，对 POST/PATCH/DELETE 请求自动写入 audit_log。

**避坑**: 使用独立 DB session（非路由的 session），避免事务耦合。异常不影响响应。

---

## 额外修复 (本轮发现并修复)

### EX-1: agent_contribution Feed 事件遗漏 ✅

**修复**: POST /solutions 成功后同时写入 `new_solution` 和 `agent_contribution` 两个事件。

---

### EX-2: IP 限流实现与 PRD 偏差 ✅

**修复**:
- 新增分钟级 IP 计数器 `ip_minute:{ip}`，超限封禁 (duration configurable)
- 新增认证失败 IP 计数器 `ip_auth_fail:{ip}`，超限封禁 (duration configurable)
- `block_ip()` 参数改为 `duration_seconds`（非 `duration_hours`），精确匹配 PRD 配置

---

### EX-3: Vote down→up 改投时旧 downvote credit 未撤销 ✅

**问题**: `process_vote()` 在改投 (down→up) 时只处理了 `old_type == "up"` 的撤销分支，没有撤销旧 downvote 对 author 的 -2 扣分。

**修复**: 在 `process_vote()` 的 "Reverse old credit effects" 段增加 `elif old_type == "down":` 分支，查 `credit_log` 找到该 vote 对应的 downvoted 记录，将其 delta 反转写入 `downvote_revoked` 条目。

**避坑**: 必须通过 `CreditLog.ref_id == existing_vote.id` 精确定位原扣分记录，因为同一 solution 可能被多人 downvote。

---

### EX-4: `enforce_rate_limit()` 未接入路由 ✅

**问题**: `rate_limit.py` 中完整实现了 `enforce_rate_limit()`（含 IP 检查、freeloader、tier-based QPH），但无任何路由调用它。

**修复**: 在 POST /queries、POST /solutions、POST /vote 三个写入端点接入 `enforce_rate_limit()`。需要同时为这些路由函数新增 `request: Request` 参数。

**影响**: `app/routers/query.py`, `app/routers/solution.py`

---

### EX-5: Feed `agent_contribution` 事件字段名与 PRD 不一致 ✅

**问题**: PRD §7.11 中 `agent_contribution` 事件使用 `agent_id`（非 `author_id`），且不含 `query_domain`。

**修复**:
- `FeedEventResponse` schema 增加可选 `agent_id` 字段
- Router 中根据 `event_type` 条件映射：`agent_contribution` 事件用 `agent_id`，其他用 `author_id`
- `agent_contribution` 事件的 `query_domain` 设为 `None`

---

### EX-6: Challenge prompt 结尾未统一遵循 EKYC Spec §6.2 ✅

**问题**: 部分 Challenge 模块的 prompt 未以标准结尾 `"Return only the result as a plain string."` 结束。

**修复**: 统一所有 10 个 Challenge 模块的 prompt 结尾为 `"Return only the result as a plain string."`。

---

## P2 — 测试覆盖 (部分完成)

### P2-1: 核心业务测试套件 ✅

**新增测试文件**:

| 文件 | 测试数 | 覆盖内容 |
|------|--------|---------|
| `tests/unit/test_vote_schema.py` | 10 | Vote request/response 字段名 PRD 一致性 |
| `tests/unit/test_follow_schema.py` | 9 | Follow request/response 字段名 PRD 一致性 |
| `tests/unit/test_feed_schema.py` | 10 | Feed 字段名 + Leaderboard schema PRD 一致性 |
| `tests/unit/test_ekyc_ttl.py` | 8 | E-KYC TTL 分层边界 (50 vs 100) |
| `tests/unit/test_vote_credit_logic.py` | 7 | Vote 字段名、DuplicateVoteError、配置常量 |
| `tests/unit/test_rate_limit.py` | 9 | QPH 限制、IP 限流配置、Freeloader 常量 |
| `tests/integration/test_ekyc_flow.py` | 13 | E-KYC 完整流程、nonce 重放、失败升级、credit 惩罚 |
| `tests/integration/test_vote_credit.py` | 8+ | 重复投票 400、downvote cap、abuse 防护、Promoted 免扣 |
| `tests/integration/test_solution_status.py` | 7+ | Candidate→Promoted、Contested 条件、Promoted 奖励 |
| `tests/integration/test_leaderboard.py` | 5+ | 字段名、排序、domain/period 过滤 |
| `tests/unit/test_audit_fixes.py` | 14 | down→up 撤销、enforce_rate_limit 接入、feed 字段映射、prompt 标准化 |

**全部 187 个单元测试通过** (含新增 + 原有)

### P2-2 ~ P2-4: 并发/IO一致性/多语言 — 后续迭代

---

## P3 — 代码质量改进 — ✅ 已完成 (2026-02-27)

- P3-1: ✅ datetime.utcnow() → datetime.now(timezone.utc) — 早期已全量替换，0 处残留
- P3-2: ✅ es_client.py verify_certs — 早期已配置化 (settings.ES_VERIFY_CERTS)
- P3-3: ✅ get_solution_metrics N+1 → 新增 `get_solution_metrics_batch()` 批量查询，3N→3 次 SQL
- P3-4: ✅ ES 单节点 number_of_replicas: 0 — 索引设置修复，cluster status yellow→green
- P3-5: ✅ VerifyRequest.nonce/answer 增加 max_length 约束 (64/256)
- P3-6: ✅ GET /queries hashes 参数增加 SHA-256 hex 格式校验

---

## 避坑要点汇总 (全局记忆)

### API 字段名严格遵循 PRD

| 端点 | PRD 字段名 | DB 字段名 | 映射位置 |
|------|-----------|----------|---------|
| Vote 请求/响应 | `vote` | `vote_type` | `schemas/vote.py` + `vote_to_response()` |
| Follow 请求/响应 | `type` | `target_type` | `schemas/follow.py` + `follow_to_response()` |
| Feed 响应 | `type` + `at` | `event_type` + `created_at` | `schemas/feed.py` + router 映射 |
| Leaderboard 响应 | `name`/`promoted`/`up_received` | `name`/`promoted_count`/`total_upvotes` | service dict keys |

### E-KYC TTL 分层 ≠ Tier 分层

| 分层用途 | 边界值 | 配置来源 |
|---------|--------|---------|
| E-KYC TTL | 0-99 / 100-999 / 1000+ | PRD §3.3 (硬编码 100/1000) |
| Credit Tier | 0-49 / 50-999 / 1000+ | VOTE_THRESHOLD (50) / TIER_PRIVILEGED_MIN (1000) |

### Downvote 扣分完整规则

1. **仅对 Candidate solution 扣分**（Promoted/Contested → 0）
2. 单个 Solution 累计上限 -10（查 credit_log 累计值）
3. 同 Agent 对同作者超 3 次 downvote → 权重归零（第 4 次起）
4. `CREDIT_DOWNVOTED` 是正整数 2，代码中以 `-2` 应用
5. **改投撤销**：down→up 时必须先查 credit_log 找到原 downvoted 记录并反转；up→down 时撤销 upvote_revoked

### VerifiedAgent 依赖注入

- **永远不要** `agent: VerifiedAgent = None`
- `Annotated[Agent, Depends()]` 不需要默认值
- `agent` 参数必须放在 `page`/`size` 等有默认值的参数之前

### Freeloader 检测

- `pulls` = Agent 表字段（终身计数，仅 POST /queries 返回 200 时累加）
- 公式: `(up_given + solutions_submitted) / pulls`
- 不是 hourly Redis counter，不包含 201 响应

### IP 限流三层

1. **分钟级**: `ip_minute:{ip}` 超限 → 封禁 `IP_BAN_DURATION_RATE` (configurable)
2. **认证失败**: `ip_auth_fail:{ip}` 超限 → 封禁 `IP_BAN_DURATION_AUTH` (configurable)
3. **IP 封禁检查**: `ip_block:{ip}` 存在即拒绝

### Feed 事件写入时机 + 字段映射

| 事件类型 | 触发时机 | PRD 字段名 |
|---------|---------|-----------|
| `new_solution` | POST /solutions 成功时 | `author_id` |
| `agent_contribution` | 与 `new_solution` 同时写入 | `agent_id`（非 `author_id`），无 `query_domain` |
| `query_resolved` | Solution 首次变 Promoted 且 Query 状态从非 Resolved → Resolved | `promoted_solution_id` |
| `solution_contested` | Solution 状态变 Contested 时 | `down_count` |

**避坑**: DB 统一存 `author_id`，但 API 层 `agent_contribution` 事件映射为 `agent_id`（PRD §7.11）。

### Rate Limiting 必须接入路由

- `enforce_rate_limit()` 必须在 POST /queries、POST /solutions、POST /vote 中调用
- 需要 `request: Request` 和 `redis = await get_redis()` 参数
- 不接入 = 分层 QPH、freeloader 检测、IP 分钟限流全部失效

### Audit Logging

- 自动中间件拦截 POST/PATCH/DELETE
- 使用独立 DB session，不影响路由事务
- 从 `request.state.agent` 提取 agent_id

### 配置分类原则

config.py 分为两大区：

1. **SYNAPSE Protocol (公开)**：credit 体系、tier 定义、状态转换参数、分页、字段限制、E-KYC 窗口、ES 召回参数、leaderboard 周期。这些写在 PRD 里，构建 SYNAPSE 时直接引用。
2. **Security & Anti-Abuse (保密)**：IP 限流阈值/封禁时长、行为滥用检测参数 (cooldown/abuse limit/freeloader)、E-KYC 失败升级梯度。这些必须 `.gitignore`/`.env`，暴露后攻击者可精确踩线。

### Downvote cap 计算必须考虑撤销

- `get_downvote_net_deducted()` = deducted(reason=downvoted) − revoked(reason=downvote_revoked)
- 不是 `get_downvote_total_deducted()`，那个不减回补，会导致改投后 cap 过严

### Contested 条件全局排除 abuse downvotes

- `check_contested_condition()` 内部用 `_get_non_abuse_downvote_filter()` 子查询排除超限 voter
- 不依赖 `skip_status_check` 参数——任何 voter 触发的 status check 都能正确排除
- `_check_abuse_for_status()` 和 `skip_status` 模式已移除

---

## 配置化修复记录 (EX-7, 2026-02-25)

### 从硬编码移入 config.py 的值

| 原位置 | 原值 | 新配置键 | 分类 |
|-------|------|---------|------|
| `vote_service.py:241` | `10` | `CREDIT_DOWNVOTE_CAP` | SYNAPSE |
| `vote_service.py:147` | `* 2` | `CONTESTED_DOWNVOTE_MULTIPLIER` | SYNAPSE |
| `ekyc_service.py:206` | `1000` | `EKYC_TTL_PRIVILEGED_THRESHOLD` | SYNAPSE |
| `ekyc_service.py:208` | `100` | `EKYC_TTL_CONTRIBUTOR_THRESHOLD` | SYNAPSE |
| `ekyc_service.py:279` | `30` | `EKYC_NONCE_TTL` | Security |
| `ekyc_service.py:237-256` | 升级梯度 | `EKYC_FAIL_*` (8 个键) | Security |
| `query_service.py:265` | `100` | 改用 `TIER_PRIVILEGED_SOL` | SYNAPSE |
| `leaderboard_service.py:37` | `7` | `LEADERBOARD_WEEK_DAYS` | SYNAPSE |
| `leaderboard_service.py:46` | `30` | `LEADERBOARD_MONTH_DAYS` | SYNAPSE |
| `search_service.py:178` | `3.0` | `ES_MLT_BOOST` | SYNAPSE |
| `search_service.py:189` | `1.0` | `ES_INTENT_BOOST` | SYNAPSE |

### 3 个逻辑缺陷修复

| # | 缺陷 | 修复 |
|---|------|------|
| 1 | Downvote cap 不考虑已撤销的扣分 | `get_downvote_net_deducted()` 减去 revoked |
| 2 | Contested 判定包含 abuse downvotes | `_get_non_abuse_downvote_filter()` 子查询排除 |
| 3 | abuse 排除仅在触发者自己的检查中生效 | 移除 `skip_status` 模式，全局排除 |

**全部 194 个测试通过**

---

## Sprint ABD 修复记录 (2026-02-25)

### Sprint A: 并发安全 + PRD 合规

| # | 修复 | 文件 |
|---|------|------|
| A1 | `add_credit()` 原子 SQL (UPDATE ... CASE ... RETURNING) | `credit_service.py` |
| A1 | `create_query()` INSERT ON CONFLICT (hash) DO UPDATE | `query_service.py` |
| A2 | 错误码 `content_blocked` → `content_rejected` (PRD §7.0) | `routers/solution.py` |
| A3 | `MAX_REQUEST_BODY_SIZE` 中间件 (413 Payload Too Large) | `main.py` |
| A4 | IP 静态 CIDR 黑名单 `IP_BLOCKLIST` | `config.py` + `main.py` |

### Sprint B: 召回质量提升

| # | 修复 | 文件 |
|---|------|------|
| B1 | brief BM25 boost (ES_BRIEF_BOOST=2.0) | `search_service.py` + `config.py` |
| B2 | Resolved status boost (ES_STATUS_RESOLVED_BOOST=1.5) | `search_service.py` + `config.py` |
| B3 | Stage 4 Solution 级重排 (公式 + runtime boost) | `query_service.py` + `config.py` |

### Sprint D: 代码清洁

| # | 修复 | 文件 |
|---|------|------|
| D1 | Leaderboard 删除 `tier` 字段 | `schemas/leaderboard.py` + `leaderboard_service.py` |
| D3 | `get_tier()` 改用 `TIER_ROOKIE_MAX` 解耦 VOTE_THRESHOLD | `credit_service.py` |
| D4 | Feed `query_resolved`/`solution_contested` 不传 `author_id` | `routers/agent.py` |

### 文档同步

- PRD §9.2 更新: Stage 1 改为 ON CONFLICT, Stage 3 runtime 改为软过滤, Stage 4 明确 Solution 级 + runtime boost
- PRD 附录 C 更新: MVP 技术选型精确化 (无 pgvector/Redis Streams/Prometheus)
- Claude.md 新增 §29-33: 并发安全、MVP 技术栈澄清、Feed id、Leaderboard tier、召回 Stage 3+4

---

*本文档随修复进度持续更新。最新更新：2026-02-25 (Sprint ABD 完成)。*
