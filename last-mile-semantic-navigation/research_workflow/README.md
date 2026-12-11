# 科研工作流与交接检查

本项目保留一条从任务书到可复现实验和论文的研究主线。项目内部研究台账保存正式证据、决策和责任分配；公开仓库只保存代码、可公开配置、可复现入口及通用规则。学校原始任务书、私人报告和未公开研究数据不得提交到这个目录。原有工程测试、公开复放与开发诊断保留其原有标签，不当成封存结果。

## 角色与交接

| 角色 | 下游可验收的交付物 |
| --- | --- |
| 文献情报 | 最近邻研究的原文出处、证据等级、技术差异及可能反证 |
| 创新研究 | 可证伪假设、最小有意义效应、比较对象、失败条件 |
| 算法与技术工程 | 固定输入/输出、代码版本、可重跑命令和边界测试 |
| 实验与统计 | 事先冻结的方案、正确的分析单位、估计值与区间、失败和偏离 |
| 科研质量审计 | 独立核查泄漏、公平性与复现性，不审核自己的产物 |
| 学术写作 | 主张对应的证据与局限，隔离开发推断和正式结论 |

中枢负责记录作者、上游任务、输入版本、证据、限制、验收条件及下一棒。通过验收后就在同轮填上下游任务与解锁条件；仅在项目运行且依赖齐全时分派，不等待日报。以“假设 × 产物 × 输入版本”去重；阻塞标明缺项、解锁条件和负责人。冲突先核对原始证据；证据不足时最多安排一次已界定的判别检查，仍未解决则降级主张或记为未决。负结果包括其适用范围及重开条件，不用加参来追逐正结果。

项目运行开关与工单状态独立。暂停时只允许保全或架构迁移，不分派研究、不恢复周期任务、不启动封存实验；缺少运行状态视为暂停。职能按证据和依赖接力，而不是六个任务永远在线。

## 科学验收门

1. **原始材料与任务约束。** 保存原件，记录学校验收项，区分约束与供论证的初始技术方案。
2. **问题与证伪。** 指定最接近的研究、可归因的差异、最低有意义效应和失败条件。
3. **工程复现。** 接口测试和可重复复放属于工程证据；开发数据、调参结果、探索性负结果不能作独立正式结论。
4. **独立预注册审计。** 正式比较前冻结对照、主要指标、预算、统计单位、样本规模、停止规则与分析方案。地图家族（含镜像、扰动）和指令模板簇（含改写、槽位变体）须分别防泄漏，先分家族后展开。用于调参的数据不得进入封存集。双键工具只能检查所提供标识，真实独立性须由审计查源。
5. **冻结后执行与分析。** 保留数据清单、配置、提交、种子与分析版本。方法之间尽量做同实例配对；不得把一个地图下的大量变体当作独立样本。按冻结方案报告估计、区间、成本及误投约束，区分支持、不支持与证据不足。所有偏离留档，不见数据改阈值或换主指标。
6. **结论审计与写作。** 主张必须连到证据和适用局限，不把局部诊断声称为因果或实地效果。

## 只读校验

在项目目录执行：

```bash
python3 -B -m research_workflow.validate research_workflow/example_maintenance.json
python3 -B -m unittest discover -v
```

校验器只读取 JSON，不写入文件、不创建正式拆分、不运行实验、不派工。通过仅表示声明结构满足约定，不证明权限、审计独立性、数据无泄漏、哈希匹配、证据真实性或结果。真实运行状态和授权须以项目台账为准，不能为了通过检查修改声明。

- 通用必填：`schema_version: 1`、`task_id`、`input_version`、`author`、数组 `evidence`/`limitations`/`acceptance`、`action`、`stage`。缺失 `project_state` 默认为 `PAUSED`。
- `maintenance` 行为只能用于同名阶段，且用途只能为 `preservation` 或 `architecture_migration`。
- `schedule_research` 与 `submit_research` 要求显式 `RUNNING`，阶段为 `development` 或 `formal`。
- `formal` 必须声明 `data_kind: "formal_independent"`、`formal_authorized: true`、`authorization_ref`、`preregistration_id`、`freeze_sha256` 和不同于 `author` 的 `reviewer`。`dual_split_acceptance` 包含 `manifest_sha256`，并在 `map_family` 和 `instruction_template` 下各记录 `accepted: true` 与 `evidence_ref`。所有哈希字段为小写十六进制 SHA-256 形式。这个清单不是审批流程，也没有提供可直接标为正式数据的演示文件。

退出码：0 = 形式检查通过，1 = 拒绝该记录，2 = 命令参数或输入文件错误。

## 沿用的可复现资产

本次迁移基线为 `79667a3a3eb1b8618a949645ba8ae9ec64a3aa59`。
不重排源代码、不覆盖历史证据；流程校验与科研结果不是同一种验收。

| 资产 | 入口 | 能证明的范围 |
| --- | --- | --- |
| 任务链与六个合成场景 | `python3 -B acceptance_check.py`；`python3 -B acceptance_report.py --output <空目录>` | 学校要求对应的工程接口、路径事件及可再生图表；固定夹具不推断总体 |
| 公开 OSM 中文指令回放 | [单单说明](../dev_diagnostics/PUBLIC_MAP_REPLAY.md)、[多单说明](../dev_diagnostics/TWO_ORDER_PUBLIC_MAP_REPLAY.md) | 公共步行底图和虚构订单；不是实际机器人许可或实地配送 |
| 地图族和模板族隔离检查 | [标签检查](../DUAL_SPLIT_MANIFEST.md) | 检出给定键的重复和配对冲突，未据此建正式留出 |
| 三层差距与策略边界 | [公开开发复算](../dev_diagnostics/README.md)、[三层界](../dev_diagnostics/OPPORTUNITY_GAP.md)、[时序消融](../dev_diagnostics/TIMING.md) | 已见开发材料；保留反证，不升级为正式效应 |
| 回归 | `python3 -B -m unittest discover -q`；`python3 -B -m unittest -q dev_diagnostics.test_paired_public_map_replay dev_diagnostics.test_two_order_public_map_replay dev_diagnostics.test_parsed_public_orders` | 项目常规测试与公开诊断的专项测试；不是独立科研样本数量 |

### 人工交接模板

- 任务 ID、主张 ID、上游 ID，输入版本及冻结时点。
- 作者、复核人、使用的数据级别与作用域。
- 交付物与复算命令、总体与适用范围、反证和已知限制。
- 验收条件及实际观测；裁决：通过／返工／阻塞／终止。
- 下一棒负责人、缺项和解锁条件；暂停状态不得派发。

正式研究的检验单位、统计门和裁决保存在私有台账。这里不保存私人链接、
任务书、客户资料、封存数据、隐藏真值或可更改运行状态的凭证。

## Context separation and domain review

Use one fresh conversation and a separate packet per review domain. The
coordinator shares minimal versioned inputs, not the whole project chat
or author opinions. Novelty reviewers compare original nearest work
without seeing the proposed method's performance. Practical-value
reviewers receive de-identified assumptions and decision costs, not
rankings. Experiment-design reviewers check strong controls and resource
parity without access to holdout outputs. Statistical reviewers freeze
metrics and sampling, then use blind labels where feasible. Independent
reproduction reviewers rerun the frozen setup before seeing expected
outputs. Record any unachievable blinding instead of calling it blind.
No domain pass compensates for a failure elsewhere.

A formal declaration additionally needs a `domain_reviews` object.
Keys `novelty`, `practical_value`, `experiment_design`, and `statistics`
are required before scheduling; submitting a formal research result also
requires `reproduction`. Each entry records a distinct `reviewer` and
`packet_id`, `context: "fresh_task"`, `decision: "pass"` and an
`evidence_ref`. The author cannot be a domain reviewer. These are checked
declarations, not proof of different real agents, actual isolation,
adequate novelty, approval, or permissions. This check does not create
conversations, disclose data, or dispatch work.
