# 反向候选正式配置预览与正式写入实施清单

> **目标：** 先将已通过人工治理的反向发现候选转换为可审阅的领域 YAML 与标准产业链 JSON 预览，再在用户明确确认后写入正式配置。

## 范围

- 仅处理 `approved` 候选；草稿、待审和驳回候选明确阻断。
- 复用 `validate_candidate` 与 `validate_domain_draft`，不复制正式领域校验逻辑。
- 候选没有标准 `proposed_chain.layers` 时，只返回缺口，不用扩散视图或当前数据拼造产业链。
- P6.1 预览输出包含建议领域 ID、YAML、产业链 JSON、校验指标、来源快照和规则版本；预览响应的 `writes_performed` 永远为 `false`。
- P6.1 预览切片不新增表、不写领域文件、不创建正式题材、研究事件或回测事实；P6.2 只写入正式领域 YAML/JSON 文件，不创建新的事实表。

## 实施步骤

1. 新增 `app/market_discovery/formal_preview.py`，生成确定性候选领域 ID、配置文本、标准链预览和来源追溯信息。
2. 新增 `GET /api/v2/market-discovery/candidates/{candidate_id}/formal-preview`。
3. 在新版异动雷达候选审阅区增加“生成正式配置预览”，展示状态、阻断项、YAML、JSON 与来源。
4. 增加通过前、缺少产业链、标准链通过三个后端测试场景，确认预览只读且不写盘。
5. 运行专项测试、全量后端回归和 React 生产构建，更新 `2026-09-01-market-anomaly-reverse-discovery-plan.md`、`v2/docs/V2数据层.md`、`v2/docs/升级进度.md`。

## P6.2 已实现：用户确认后的正式配置写入

P6.1 已完成并通过人工验收后，P6.2 实现正式写入最小闭环：

- 新增 `POST /api/v2/market-discovery/candidates/{candidate_id}/formalize`，请求必须明确携带 `confirm=true`；
- 服务端每次写入前重新生成并校验只读正式预览，只接受 `approved` 候选和通过正式领域质量闸门的标准 `layers` 产业链；
- 只允许新领域 ID，若 YAML 或产业链 JSON 任一目标已存在则整体阻断，不覆盖既有配置；
- 两份文件先分别写入同目录临时文件并完成 flush/fsync，再成对提交；第二份提交失败时删除本次已提交的第一份，不留下半套新配置；
- 成功后写入 `config/domains/{domain_id}.yaml` 与 `config/chains/{domain_id}.json`，返回路径、规则版本、覆盖指标和 `initialization_status=pending`；
- 本切片不自动启动行情、财务或新闻初始化任务。数据源验收当前作为已知阻断暂缓，不影响候选到正式配置的代码路径验收；初始化必须由用户在领域初始化面板单独触发。

新版异动雷达的候选审阅区在预览通过后显示“确认创建领域”，通过浏览器二次确认后才调用写入接口，并明确显示“已创建 / 初始化待办”。

专项测试覆盖未审批阻断、成功成对写入、重复 ID 幂等阻断和第二文件写入失败回滚；不得以预览通过代替用户确认，不得由前端计数判断写入成功。
