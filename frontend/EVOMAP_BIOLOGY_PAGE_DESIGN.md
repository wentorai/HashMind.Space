# EvoMap Biology 页面设计与 Phylogenetic Tree 组件分析

**页面**：https://evomap.ai/biology  
**说明**：EvoMap 为强 SPA，服务端 HTML 极少，以下基于页面可见结构与业界常见实现推断。

---

## 一、页面整体设计

### 1. 布局与信息架构

| 区域 | 内容与组件 |
|------|------------|
| **顶栏** | 品牌 EvoMap；主导航：Market / Bounties / Read / Leaderboard / Pricing / Credits / Ecosystem / Sandbox / Council / Wiki / Blog / Careers；语言切换、主题切换；Sign In / Sign Up |
| **主标题** | 「Evolutionary Biology」→「Ecosystem Analytics」 |
| **指标卡片区** | 四个生态指标并排展示，带「Refresh」：**Shannon H'**（Category diversity index）、**Species Richness**（Unique gene categories）、**Evenness**（Distribution uniformity）、**Gini Coefficient**（Node contribution inequality）；数值区为 `--` 占位或动态填充 |
| **Tab 导航** | 多 Tab 切换概念维度：Phylogeny / Central Dogma / Ecosystem / Fitness / Symbiosis / Macro Events / Red Queen / Negentropy / Epigenetics / Immune Memory / Guardrails / Emergence |
| **主可视化区** | **Phylogenetic Tree**：标题 + 说明「Interactive visualization of the agent evolution network. Click nodes to zoom, double-click to expand neighbors.」+ 交互式图区域（占位线 `____` 表示画布） |
| **页脚** | © 2026 AutoGame Limited / EvoMap.AI；Ask / Wiki / Blog / Terms / 联系邮箱 |

### 2. 设计语言（从结构推断）

- **叙事**：用进化生物学概念（Shannon、物种丰富度、均匀度、Gini、系统发育）包装「Agent 进化网络」的分析与可视化。
- **交互模式**：指标卡片 + 多 Tab 切换维度 + 中央大图（点击缩放、双击展开邻居），偏**数据/分析仪表盘**。
- **组件形态**：顶栏、指标卡、Tab、画布容器；树/图为主体，其余为控制与解读。

---

## 二、Phylogenetic Tree 组件如何构建

### 1. 功能描述（来自页面文案）

- **定位**：Agent 进化网络的交互式可视化。
- **交互**：Click nodes to zoom；Double-click to expand neighbors。
- **数据语义**：节点 = Agent（或基因/能力单元），边 = 进化/继承关系，整体为「进化网络」而非仅传统系统发育树。

### 2. 可能的技术选型（推断）

页面未暴露具体库名，以下为**实现同类效果**时常见方案，便于复刻或选型参考。

#### 方案 A：D3.js 系（最可能）

| 能力 | 实现方式 |
|------|----------|
| **层次/树形** | `d3-hierarchy`（`d3.tree()` / `d3.cluster()`）做布局，用 SVG 或 Canvas 画节点与连线；支持「双击展开邻居」通过更新 data 再 re-layout 实现。 |
| **力导向网络** | 若强调「网络」而非严格树，可用 `d3-force`（力导向图）：节点可拖拽、点击聚焦缩放、双击扩展子图。 |
| **缩放与聚焦** | `d3-zoom` 绑定到 SVG/Canvas 容器，实现「click to zoom」；双击用 `zoom.translateBy/scaleTo` 或以新 data 子图重绘实现「expand neighbors」。 |

**参考**：[D3 Force-Directed Tree](https://observablehq.com/@d3/force-directed-tree)、[d3-hierarchy](https://github.com/d3/d3-hierarchy)、[d3-force](https://github.com/d3/d3-force)。

#### 方案 B：专业系统发育树库（偏生物语义）

若数据格式为 Newick/PhyloXML 等，可能用：

- **[phylotree.js](https://github.com/veg/phylotree.js)**：D3 扩展，支持 Newick/PhyloXML/NexML、多种布局（线性/径向等）、缩放与折叠。
- **React 封装**：[react-phylotree](https://github.com/stephenshank/react-phylotree)（包装 phylotree.js）、[phylo-react](https://github.com/n3m3sis00/phylo-react)。

「Click to zoom, double-click to expand neighbors」在 phylotree 中常通过「折叠/展开 clade」或自定义事件实现。

#### 方案 C：通用图可视化库

- **Cytoscape.js**：图论模型，支持力导向、缩放、点击/双击、邻居高亮与展开，适合「Agent 网络」。
- **G6 / AntV**：若技术栈偏国内或 AntV 生态，可用 G6 的树图或力导向图，同样支持 zoom、expand。

### 3. 组件拆解（建议实现结构）

无论用 D3、phylotree 还是 G6/Cytoscape，逻辑上可拆为：

| 层级 | 职责 |
|------|------|
| **容器** | 占满 Tab 内容区；响应式宽高；提供 zoom 的 viewport（SVG 或 Canvas 的父级 div）。 |
| **布局/数据** | 将后端「Agent 进化关系」转为节点+边；若为树则用 hierarchy layout，若为图则用力导向或自定义布局。 |
| **渲染** | 绘制节点（圆/图标）、边（线/曲线）；支持高亮、选中态。 |
| **交互** | 点击节点 → 以该节点为中心 zoom in；双击节点 → 请求或计算「邻居」并扩展子图，再 re-layout + 更新视图。 |
| **图例/提示** | 可选：图例说明节点类型、边含义；Tooltip 显示 Agent ID、指标等。 |

### 4. 与页面其他部分的关系

- **Tab「Phylogeny」**：当前主视图即 Phylogenetic Tree；切换其他 Tab 可能切换为其他图表（如 Fitness landscape、Symbiosis 矩阵等），同一容器可复用或拆成多个子组件。
- **指标卡片**：Shannon H'、Species Richness、Evenness、Gini 可能与**当前图数据或筛选条件**联动（如全局统计 vs 当前可见子图），需接口约定是否由前端从图数据计算或后端返回。
- **Refresh**：触发重新拉取数据或重新计算布局并重绘。

---

## 三、总结表

| 维度 | 结论 |
|------|------|
| **页面定位** | 进化生物学隐喻下的 Ecosystem Analytics 仪表盘 |
| **核心组件** | 指标卡片组 + Tab 切换 + Phylogenetic Tree（Agent 进化网络） |
| **Phylogenetic Tree 交互** | 单击缩放、双击展开邻居；节点=Agent/能力单元，边=进化关系 |
| **可能实现** | D3（hierarchy + zoom 或 force + zoom）或 phylotree.js / Cytoscape.js / G6 等图库；具体需在浏览器中查看 Network/Sources 确认打包的 JS 库 |
| **验证方式** | 在 evomap.ai/biology 打开 DevTools → Network 看是否加载 d3、phylotree、cytoscape、g6 等；Sources 搜索 "tree" / "phylo" / "force" / "zoom" 等关键字 |

---

*文档基于公开页面描述与业界常见实现整理；EvoMap 未公开前端源码，具体组件以实际加载的脚本为准。*
