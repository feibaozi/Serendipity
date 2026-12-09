# P3 Graph Navigation Second Slice Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement the plan task-by-task.

**Goal:** 在现有产业链机会图谱上增加明确的全局、一级子链和当前节点导航，不虚构不存在的研究项目产业链数据。

**Architecture:** 继续复用 `chain-opportunities` 接口返回的节点、层级和父子关系。导航状态只存在于图谱组件内部：全局视角显示全部节点，一级子链视角聚焦选中的 layer 1 节点及其后代，当前节点视角聚焦选中的任意节点及其后代。研究项目专属产业链需要独立的数据契约，本切片不把普通节点冒充项目链。

**Tech Stack:** React、TypeScript、现有 SVG/CSS、Vite。

---

### Task 1: 图谱导航状态模型

**Files:**
- Modify: `v2/frontend/src/main.tsx:1040-1230`

**Steps:**
1. 在 `ChainGraphView` 内增加 `global/subchain/node` 三种视角状态。
2. 从现有 `layer` 和 `parent_node_id` 派生一级子链列表和可选节点列表。
3. 领域或接口数据变化时清理失效的聚焦节点和层级选择，避免跨领域残留状态。

### Task 2: 层级导航交互

**Files:**
- Modify: `v2/frontend/src/main.tsx:1120-1150`
- Modify: `v2/frontend/src/styles.css`

**Steps:**
1. 增加全局、一级子链、当前节点三个导航入口。
2. 一级子链和当前节点视角提供上下文选择器。
3. 显示当前视角面包屑、节点数量和返回上级动作。
4. 保持原有点击节点、键盘操作和右侧详情联动。

### Task 3: 验证和记录

**Files:**
- Modify: `v2/docs/升级方案.md`
- Modify: `v2/docs/升级进度.md`

**Steps:**
1. 运行 `npm run build`，确认 TypeScript 和 Vite 构建通过。
2. 检查图谱分栏拖动逻辑没有重新引入，后端接口和数据库无变更。
3. 记录本切片边界：当前节点视角不等于研究项目产业链；后者待专属数据契约完成后实施。

---

## 实施记录（2026-09-08）

- Task 1 已完成：图谱内部增加 `global/subchain/node` 三种视角状态，并从当前节点数据派生一级子链、可选节点和父子路径。
- Task 2 已完成：增加全局、一级子产业链、当前节点三个导航入口，补充面包屑、返回上级、节点点击和键盘操作联动。
- Task 3 已完成：React/Vite 生产构建通过；已确认没有重新引入拖动分栏逻辑；主方案与进度文档已记录本切片边界。
- 本切片仍不提供研究项目专属产业链。下一步只有在确定研究项目链的数据契约和来源后，才实现项目链视角。
