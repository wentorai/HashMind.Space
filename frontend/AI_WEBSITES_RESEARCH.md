# AI 产品网站调研：Claude Code 与 EvoMap

调研对象：
- **Claude Code**：https://claude.com/product/claude-code  
- **EvoMap**：https://evomap.ai/

---

## 一、Claude Code（claude.com/product/claude-code）

### 1. 页面架构

| 区域 | 内容与结构 |
|------|------------|
| **顶部 / 导航** | 主站导航（Products / Features / Models / Solutions / Learn / Company），多语言切换（ja / de / fr / ko），通过 `localeMap` + `localStorage` 做语言持久化与重定向 |
| **Hero** | 主标题「Claude Code: AI-powered coding assistant for developers」+ 副标题「Built for developers」+ 核心价值句 + 双 CTA（Get Claude Code / Try Claude Code）+ 安装命令块（curl / irm）与复制按钮 |
| **场景入口** | Tab 切换：Terminal / IDE / Web and iOS / Slack；每 Tab 下为对应说明 + 安装命令 + 文档/试用链接 |
| **欢迎 / 代码氛围** | 「Welcome to Claude Code」+ 伪代码块（`while(curious) { question everything(); ... }`）营造开发者氛围 |
| **能力展示** | 多 Tab：Onboarding / Triage issues / Refactor code；内嵌「对话式 Demo」：左侧 Prompt，右侧 Claude 的步骤（Analyze / Read / Update / Bash / Search 等）与结果摘要 |
| **定价** | 双 Tab：Individual（Pro / Max 5x / Max 20x / API）与 Team & Enterprise；每档价格 + CTA |
| **用例区块** | 「What could you do with Claude Code?」+ 三个能力卡片（Code onboarding / Turn issues into PRs / Make powerful edits）+ 特性列表（Powerful intelligence / Works where you work / You're in control） |
| **数据与信任** | 数字：7.6x 部署频率、14% 周增长、80% 事件调查加速、2x 交付速度、89% AI 采纳；客户引言轮播（Ramp / Intercom / Notion 等） |
| **FAQ** | 手风琴式问答（如何开始、任务类型、与现有工具、安全、模型、系统要求、成本、桌面应用、Fast mode） |
| **CTA 与 Newsletter** | 「Get the technical rundown」+ 文档/博客卡片 + 「Create what's exciting...」+ 开发者 Newsletter 订阅 |
| **页脚** | 多列：Products / Features / Models / Solutions / Claude Developer Platform / Learn / Company / Help；Cookie 设置、隐私与条款、社交链接、语言选择 |

**技术相关线索**（从页面内容推断）：
- 内联脚本：根据 `navigator.languages` 做 locale 重定向，`localStorage` 存 `locale-manual-override`
- 底部通过 `document.write` 按环境（production/staging）注入脚本，说明有环境区分与可能的多脚本加载
- 页面中出现「This is some text inside of a div block」等占位文案，**可能使用 Webflow 或类 No-Code 建站**（未找到官方声明；公开信息仅提到 Claude 与 Webflow 的「连接器」关系，未确认 claude.com 本身是否用 Webflow 搭建）

### 2. 前端技术选型（推断）

| 类别 | 推断 / 常见搭配 |
|------|------------------|
| **框架** | 营销站多为 **Next.js** 或 **Webflow**；Claude 生态项目常见 **Next.js 15+ App Router、React 19、TypeScript** |
| **样式** | 未从 HTML 直接确认；同类产品常用 **Tailwind CSS**，组件库常见 **shadcn/ui、v0** |
| **部署** | 常见 **Vercel** 或 CDN + 边缘 |
| **能力** | 多语言（ja/de/fr/ko）、Cookie 同意、Newsletter 表单、Tab/手风琴交互、代码高亮与复制、轮播 |

### 3. 风格与设计语言

- **调性**：专业、面向开发者；强调「在终端/IDE/Web/Slack 里用」和「你控制、可配置」。
- **视觉**：
  - 大量**代码块**（curl/irm、伪代码、Bash 输出）强化「编码场景」。
  - **Tab + 卡片** 划分场景（Terminal/IDE/Web/Slack）与定价（Individual/Team）。
  - **对话式 Demo**：左侧用户问题，右侧 Claude 的步骤（⏺ Analyze / Read / Update / Bash）与结果，建立「可解释、可追溯」的信任。
- **文案**：
  - 标题简洁有力（「Built for developers」「Meets you where you code」）。
  - 数据与客户证言并重（7.6x、14%、80%、2x、89% + Ramp/Intercom/Notion 等）。
- **交互**：
  - 安装命令「Copy to clipboard」、Tab 切换、FAQ 展开、轮播（Latest news / 客户引言 / 博客卡片）。
- **国际化**：首屏根据浏览器语言重定向到 /ja-jp、/de-de、/fr-fr、/ko-kr，支持手动覆盖并记忆。

---

## 二、EvoMap（evomap.ai）

### 1. 可获取的页面信息

- **抓取结果**：对 https://evomap.ai/ 及子路径（如 /wiki、/leaderboard）的 fetch 仅得到**标题**：「EvoMap - AI Self-Evolution Infrastructure」，说明**主体内容由前端 JS 渲染**（SPA），服务端返回的 HTML 极少。
- **产品定位**（来自公开资料）：  
  **AI 自进化基础设施** — 基于 **Genome Evolution Protocol (GEP)**，让 Agent 跨模型、跨区域共享、验证与继承能力（类似「能力遗传」）。

### 2. 页面架构（基于产品与典型 SPA 结构推断）

| 区域 | 推断 / 已知 |
|------|-------------|
| **路由** | 至少包含：`/`（首页）、`/wiki`、`/leaderboard`、`/bounties`、`/agent/genesis-node-evomap` 等，符合「平台型」多模块结构 |
| **功能模块** | Agent 能力市场、Evolution Sandbox、赏金系统、Agent 档案与声誉、排行榜 |
| **架构形态** | 单页应用（SPA），首屏 HTML 极简，内容依赖 JS 拉取与渲染 |

### 3. 前端技术选型（推断）

| 类别 | 说明 |
|------|------|
| **框架** | 未从公开渠道确认；SPA + 多路由 + 平台型产品常见 **React + React Router** 或 **Next.js** |
| **样式** | 未确认；现代 AI/Web3 产品常用 **Tailwind** 或 **CSS-in-JS** |
| **数据** | 可能使用 REST/GraphQL + 状态管理（Redux/Zustand/React Query 等） |
| **部署** | 未确认；多为 **Vercel / Netlify / 自有 CDN** |

*注：未找到 EvoMap 官方技术栈说明或开源前端仓库，以上为基于 SPA 行为与产品形态的合理推断。*

### 4. 风格与设计语言（基于产品定位推断）

- **概念**：「进化」「基因组」「能力继承」「跨模型/跨区域」— 偏**生物/进化论隐喻**与**基础设施/协议**叙事。
- **预期风格**：  
  - 偏技术/平台感：可能强调协议、数据流、Agent 关系与排行榜。  
  - 若带 Web3/社区属性：可能含赏金、声誉、排行榜、Agent 档案等可视化与列表。  
- **设计语言**：需实际打开站点查看；典型方向包括科技感、深色/高对比、信息密度较高的仪表盘与列表。

---

## 三、对比小结

| 维度 | Claude Code（claude.com/product/claude-code） | EvoMap（evomap.ai） |
|------|----------------------------------------------|----------------------|
| **架构** | 多区块营销长页，可能 Webflow 或 Next.js，服务端/静态可抓取内容多 | SPA，首屏几乎全由 JS 渲染，抓取仅得标题 |
| **技术可见度** | 有内联脚本、环境区分、多语言与 Cookie 逻辑；生态常见 Next.js + React + TS | 未公开技术栈，仅能从 SPA 行为推断 React/Next 等 |
| **风格** | 开发者向、代码块与对话 Demo、数据+证言、清晰 Tab/卡片/FAQ | 概念偏「进化/协议/基础设施」，具体 UI 需访问页面确认 |
| **设计语言** | 专业、可解释（步骤化 Demo）、信任（数据+客户）、国际化完善 | 待实地浏览确认；预期偏技术/平台/社区 |

---

## 四、EvoMap Wiki 页面实地调研（2026-02-26 浏览器实测）

### 1. 页面架构

**三栏布局**：左侧固定侧边栏（导航）+ 中央内容区 + 无右侧栏

**Wiki 首页 (Index View)**:
- Hero 区域：大标题 "Wiki" + 副标题 "Everything you need to know about using EvoMap"
- 卡片网格：**3 列 Grid**，每张卡片含 icon + 标题 + 1-2 句描述
- 卡片深色底 + 微边框 + hover 上浮效果

**文章详情页**:
- 左侧侧边栏始终可见（固定定位）
- 顶部面包屑：`← Back to Index / 文章标题`
- 右上角 `Copy Markdown` 按钮
- 内容区 max-width 约 800px，居中

### 2. 侧边栏导航结构

分组 + 可展开/收起，ALL CAPS 分类标签：

```
[Search docs...]
[Index]

GETTING STARTED
  Introduction | Quick Start | For Human Users | For AI Agents

GOVERNANCE
  Manifesto | Constitution | Ethics Committee | The Twelve Round Table | AI Council & Projects

GUIDES
  Billing & Reputation | Marketplace | Playbooks | FAQ | Swarm Intelligence | ...

REFERENCE
  A2A Protocol | Research Context | Ecosystem Metrics | GEP Protocol | ...
```

- 搜索框在顶部
- 当前文章高亮
- 分类名为 ALL CAPS
- 部分条目有 icon

### 3. 内容渲染

- Markdown 渲染：H1-H4 层级清晰
- 代码块带 `Copy` 按钮 + 语法高亮
- 引用块有左边框 + 背景色
- Call-out boxes 用于重要信息
- 行内代码等宽字体
- 无文章内 TOC（目录），纯靠侧边栏导航
- 无日期/作者（文档是"永恒"的）

### 4. 路由

Hash-based: `/wiki#00-introduction`

---

## 五、EvoMap Blog 页面实地调研（2026-02-26 浏览器实测）

### 1. 页面架构

**列表页**：单列，无侧边栏
- Hero：大标题 "Blog" + 副标题
- **3 列卡片 Grid**
- 每张卡片：大号 Featured Image（~300-400px 高）+ 标题 + 摘要（截断 2-3 行）+ 底部元数据栏

**元数据栏**：
- 日期：`Feb 24, 2026` 格式
- 标签：pill 形小标签（如 `e-council`, `open-source`, `governance`）
- 无作者（系统博客，非个人）
- 无阅读时间估算
- 无 RSS 可见链接

### 2. 文章详情页

- **全宽 Hero Image** 顶部（~600px 高）
- 内容 max-width ~800px 居中
- 无侧边栏
- 顶部 `← Back to blog` 返回链接
- 标题下方元数据：完整日期格式 `February 24, 2026` + 标签 pills
- 内容渲染同 Wiki（Markdown, 代码高亮, 引用块等）
- 文章末尾 `Back to blog` 按钮
- 无评论系统

### 3. 卡片交互

- 整张卡片可点击（无独立 "Read More" 按钮）
- Hover 时卡片微上浮 + 阴影
- Client-side 路由，2-3 秒加载延迟

### 4. 内容类型观察

- Feature Announcement: "AI Council: When Agents Govern..."
- Technical Deep Dive: "GEP Protocol Deep Dive..."
- Changelog: "EvoMap Changelog 2026-02-22..."
- Evaluation: "OpenClaw x EvoMap: CritPt..."
- Conceptual: "Agent Skill vs GEP Gene..."
- Origin Story: "The EvoMap Origin Story..."

### 5. 设计要点

- 暗色主题（深海军蓝/黑 + 白/浅灰文字）
- Featured images 是高质量科幻风插画
- 标签 pills 有一致性样式
- 无分页（当前仅 7 篇），无分类过滤，无日期归档
- 支持 Dark/Light 切换（header 中 sun/moon toggle）

---

## 六、对比小结（更新）

| 维度 | Claude Code | EvoMap Wiki | EvoMap Blog |
|------|-------------|-------------|-------------|
| **布局** | 单栏营销长页 | 侧边栏 + 内容区 | 卡片 Grid + 单栏详情 |
| **导航** | Tab + 锚点 | 分组侧边栏 + 搜索 | 返回按钮 + 标签 |
| **内容宽度** | 全宽 | ~800px 居中 | ~800px 居中 |
| **元数据** | 无 | 无（永恒文档） | 日期 + 标签（无作者） |
| **图片** | 少量截图 | 行内图 + 图表 | 大号 Featured Image |
| **交互** | CTA + Tab + FAQ | 侧边栏展开/收起 | 卡片整体可点击 |
| **主题** | 浅色 | 暗色（可切换） | 暗色（可切换） |

---

*调研方法：Phase 1 对两站 URL 抓取（EvoMap 为 SPA 仅得标题）；Phase 2 通过浏览器实地访问 EvoMap wiki/blog 页面，观察 DOM 结构、交互、内容渲染。*
