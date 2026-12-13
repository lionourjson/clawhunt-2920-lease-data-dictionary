# 租约（Lease）生命周期状态、续约节点与排他约束规范

本文档定义 `lease`（租约）对象的生命周期状态机、续约任务触发节点及工位排他占用约束，与 [lease_data_dictionary.md](lease_data_dictionary.md) 配套使用。

---

## 1. 租约生命周期状态机（共 5 个状态）

租约状态枚举 `status` 包含以下 **5 个状态**：`待起租`、`履约中`、`即将到期`、`已续约`、`已退租`。

### 1.1 状态流转图

```mermaid
stateDiagram-v2
    [*] --> 待起租 : 创建租约且 current_date < start_date
    待起租 --> 履约中 : 到达起租日 (current_date >= start_date)
    待起租 --> 已退租 : 起租前解约/取消 (填写 terminate_date 与 terminate_reason_tag)
    履约中 --> 即将到期 : 进入到期前60天窗口 (end_date - current_date <= 60天)
    履约中 --> 已退租 : 提前退租 (填写 terminate_date 与 terminate_reason_tag)
    即将到期 --> 已续约 : 完成续签新租约并生效
    即将到期 --> 已退租 : 到期退租或提前退租 (填写 terminate_date 与 terminate_reason_tag)
    已续约 --> [*]
    已退租 --> [*]
```

### 1.2 各状态进入条件、允许流转与终态约束

| 状态 | 进入条件（Entry Criteria） | 允许流转目标 | 终态约束与业务规则 |
| :--- | :--- | :--- | :--- |
| **`待起租`** | 1. 租约记录创建完成（`lease_no`、`tenant_company_id`、`space_units`、`start_date`、`end_date`、`monthly_rent_fen` 等必填项校验通过）；<br>2. 通过工位排他占用校验；<br>3. 当前业务日期 `< start_date`。 | `履约中`、`已退租` | 初始默认状态；已锁定工位资源，不可直接跳至 `已续约`。 |
| **`履约中`** | 1. 前置状态为 `待起租`（或补录历史租约时 `start_date <= current_date` 且剩余租期 `> 60` 天）；<br>2. 当前业务日期满足 `start_date <= current_date` 且 `end_date - current_date > 60 天`。 | `即将到期`、`已退租` | 租约正常履行期间；允许更新 `renewal_intent`（续约意向）。 |
| **`即将到期`** | 1. 前置状态为 `履约中`（或创建时剩余租期已 `<= 60` 天）；<br>2. 当前业务日期满足 `current_date <= end_date` 且 `(end_date - current_date) <= 60 天`（即到达 `T-60d` 节点）。 | `已续约`、`已退租` | 触发续约跟进阶段；若租期已过 `end_date` 仍未办理续约或退租，系统告警并由运营人工确认转为 `已续约` 或 `已退租`。 |
| **`已续约`** | 1. 前置状态为 `即将到期`（或 `履约中` 提前完成续签）；<br>2. 已生成并签署关联的新续签租约（新租约起租日通常为原 `end_date + 1 天`），完成续约交接。 | 无（**终态**） | **终态不可逆**：不得再流转回 `待起租`、`履约中`、`即将到期` 或 `已退租`；核心业务字段只读。 |
| **`已退租`** | 1. 前置状态为 `待起租`、`履约中` 或 `即将到期`；<br>2. 已填写退租日期 `terminate_date` 及流失原因标签 `terminate_reason_tag`（引用标签字典 `churn_reason`）。 | 无（**终态**） | **终态不可逆**：不得再流转回其他任何状态；释放自退租生效日之后的工位排他占用。 |

> **终态约束汇总**：`已续约` 与 `已退租` 为租约对象的两个**终态**。一旦进入终态，任何状态机迁移请求均应返回 `409 Conflict`（或业务状态非法错误）。

---

## 2. 续约任务触发节点（`T-60d` 与 `T-30d`）

系统通过每日定时调度任务（如每日 `02:00 UTC+8`）扫描所有 `deleted_at IS NULL` 且 `status IN ('履约中', '即将到期')` 的有效租约，在**到期前 60 天**与**到期前 30 天**各生成一次续约跟进任务。

### 2.1 触发节点定义

| 触发节点 | 触发条件 | 生成任务动作 | 幂等去重标记（`renewal_task_flags`） |
| :--- | :--- | :--- | :--- |
| **到期前 60 天（`T-60d`）** | `(end_date - current_date) <= 60 天` 且 `renewal_task_flags.t60_generated == false` 且 `status IN ('履约中', '即将到期')` | 1. 创建 1 条「60天续约跟进任务」（通知招商/运营负责人）；<br>2. 若当前状态为 `履约中`，同步将 `status` 流转为 `即将到期`；<br>3. 更新 `renewal_task_flags.t60_generated = true`、记录 `t60_generated_at` 与 `t60_task_id`。 | `t60_generated: true` |
| **到期前 30 天（`T-30d`）** | `(end_date - current_date) <= 30 天` 且 `renewal_task_flags.t30_generated == false` 且 `status IN ('履约中', '即将到期')` | 1. 创建 1 条「30天续约催办/退租确认任务」（若 `renewal_intent == '不续约'` 则附带退租准备提醒）；<br>2. 更新 `renewal_task_flags.t30_generated = true`、记录 `t30_generated_at` 与 `t30_task_id`。 | `t30_generated: true` |

### 2.2 幂等性与边界处理

1. **严格各生成一次**：即使定时任务因故障重跑或补偿执行，由于 `renewal_task_flags` 中分别维护了 `t60_generated` 和 `t30_generated` 布尔标记，结合数据库事务锁（`SELECT ... FOR UPDATE`），确保同一租约在 `T-60d` 和 `T-30d` 节点**各仅生成一次**续约任务，绝不重复建单。
2. **短租期补偿**：若租约总周期不足 60 天（或补录历史租约时已不足 30 天），定时任务按上述条件会在首次扫描时依次补齐尚未生成的节点任务（`T-60d` / `T-30d`），并置位对应标记。
3. **终态跳过**：若租约已进入 `已续约` 或 `已退租` 终态，即使尚未到达或刚到达对应天数，均不再生成任何续约任务。

---

## 3. 同一工位同时间段排他占用约束

### 3.1 业务规则定义

**排他占用核心规则**：**同一工位（`space_unit_id`）在同一时间段（闭区间 `[start_date, end_date]`）内，只能属于一份有效租约。**

- **有效租约范围**：满足 `deleted_at IS NULL` 且 `status IN ('待起租', '履约中', '即将到期')` 的租约（`已续约` 与 `已退租` 不再占用后续有效租期，或在其实际结束日之后释放资源）。
- **时间段闭区间重叠判定**：对于任意两份有效租约 $A$ 和 $B$，若它们包含同一个 `space_unit_id`，则两者的租期 $[A.\text{start\_date}, A.\text{end\_date}]$ 与 $[B.\text{start\_date}, B.\text{end\_date}]$ 不得存在交集。重叠判定条件为：
  $$A.\text{start\_date} \le B.\text{end\_date} \quad \text{AND} \quad A.\text{end\_date} \ge B.\text{start\_date}$$
  若上述条件成立，则判定为工位时段冲突，系统必须拒绝创建或修改租约，并返回冲突的 `lease_no` 与 `space_unit_id`。

### 3.2 数据库层强制约束实现（PostgreSQL 16）

为防止高并发场景下应用层校验出现竞态条件（Race Condition），建议在 PostgreSQL 16 中启用 `btree_gist` 扩展，通过子表 `lease_space_units` 建立数据库级**排除约束（Exclusion Constraint）**：

```sql
-- 1. 启用 btree_gist 扩展
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- 2. 租约-工位占用明细表（与 leases.space_units 同步维护）
CREATE TABLE lease_space_units (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    org_id UUID NOT NULL,
    site_id UUID NOT NULL,
    lease_id UUID NOT NULL REFERENCES leases(id),
    space_unit_id UUID NOT NULL,
    occupied_period DATERANGE NOT NULL, -- 闭区间转换：[start_date, end_date + 1) 即 '[]'
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    deleted_at TIMESTAMPTZ NULL,
    -- 3. 数据库级排他约束：同一工位在同一时间段内只能属于一份有效租约
    CONSTRAINT uq_space_unit_exclusive_period
        EXCLUDE USING gist (
            space_unit_id WITH =,
            occupied_period WITH &&
        )
        WHERE (is_active = TRUE AND deleted_at IS NULL)
);
```

> **约束说明**：
> - `occupied_period` 使用 PostgreSQL `DATERANGE(start_date, end_date, '[]')`（自动规范化为 `[start_date, end_date + 1)`），`&&` 操作符精确检测任意日期区间重叠（含端点重合，如同一天起止）。
> - 当租约状态变更为 `已退租` 或 `已续约`（或软删除 `deleted_at IS NOT NULL`）时，同步将 `lease_space_units.is_active` 置为 `FALSE`（或截断 `occupied_period` 至实际退租日），从而立即释放该工位在后续时间段的可租用状态。
