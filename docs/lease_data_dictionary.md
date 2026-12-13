# 租约（Lease）对象数据字段字典

## 1. 对象概览

| 属性 | 说明 |
| :--- | :--- |
| **对象英文名** | `lease` |
| **物理表名（PostgreSQL 16）** | `leases` |
| **所属阶段与模块** | Stage 1 蓝图与命名 · 数据字典与标签字典初稿 |
| **核心职责** | 记录会员企业与空间站点之间的工位/空间单元租赁契约、租期、租金与押金（分）、续约意向、续约任务触发标记及退租流失原因 |
| **技术栈对齐** | Python 3.11+ / FastAPI / SQLAlchemy 2 / Alembic / PostgreSQL 16 |

> **统一技术约定**：
> 1. 所有业务表统一包含 `id(UUID)`、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`（软删除）。
> 2. 金额字段（`monthly_rent_fen`、`deposit_fen`）一律以**「分」存整数**（PostgreSQL `BIGINT` / Python `int`），严禁使用浮点数或 `NUMERIC` 以外的非整型存储金额。
> 3. 仅使用虚构测试数据，不包含任何真实企业或个人信息。

---

## 2. 统一基础字段（Base Fields）

| 字段名 (`field_name`) | 中文名称 | PG 类型 | Python 类型 | 可空 | 默认值 | 敏感级 | 说明与约束 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `id` | 主键 ID | `UUID` | `uuid.UUID` | 否 | `gen_random_uuid()` | L1 | 全局唯一主键（UUID v4） |
| `org_id` | 组织 ID | `UUID` | `uuid.UUID` | 否 | - | L2 | 多租户组织隔离键；外键/索引字段 |
| `site_id` | 站点 ID | `UUID` | `uuid.UUID` | 否 | - | L2 | 所属空间站点/园区 ID |
| `created_at` | 创建时间 | `TIMESTAMPTZ` | `datetime.datetime` | 否 | `CURRENT_TIMESTAMP` | L1 | UTC 创建时间戳 |
| `created_by` | 创建人 ID | `UUID` | `uuid.UUID` | 否 | - | L2 | 创建该租约记录的用户 UUID |
| `updated_at` | 更新时间 | `TIMESTAMPTZ` | `datetime.datetime` | 否 | `CURRENT_TIMESTAMP` | L1 | UTC 最近一次更新时间戳 |
| `deleted_at` | 软删除时间 | `TIMESTAMPTZ` | `datetime.datetime \| None` | 是 | `NULL` | L1 | 软删除标记；`NULL` 表示有效记录，非 `NULL` 表示已软删除 |

---

## 3. 业务域字段（Domain Fields）

| 字段名 (`field_name`) | 中文名称 | PG 类型 | Python 类型 | 可空 | 默认值 | 敏感级 | 枚举 / 引用 / 约束说明 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `lease_no` | 租约编号 | `VARCHAR(64)` | `str` | 否 | - | L2 | 同组织内唯一（`UNIQUE (org_id, lease_no) WHERE deleted_at IS NULL`）；示例：`LSE-2026-0001` |
| `tenant_company_id` | 租户企业 ID | `UUID` | `uuid.UUID` | 否 | - | L2 | 引用会员企业对象 `company.id`（当前通过接口桩/Mock 对接） |
| `contract_id` | 关联合同 ID | `UUID` | `uuid.UUID \| None` | 是 | `NULL` | L3 | 引用合同对象 `contract.id`（接口桩/Mock）；草签阶段可空，进入履约前建议关联 |
| `space_units` | 空间单元或工位清单 | `JSONB` | `list[dict]` | 否 | `'[]'::jsonb` | L2 | 非空数组，记录租约绑定的工位/空间单元明细；受**同一工位同一时间段排他占用约束** |
| `start_date` | 起租日 | `DATE` | `datetime.date` | 否 | - | L2 | 租期起始日期（闭区间左端点）；约束 `start_date <= end_date` |
| `end_date` | 到期日 | `DATE` | `datetime.date` | 否 | - | L2 | 租期结束日期（闭区间右端点）；约束 `end_date >= start_date` |
| `monthly_rent_fen` | 月租金（分） | `BIGINT` | `int` | 否 | `0` | **L4** | 整数分存储；`CHECK (monthly_rent_fen >= 0)`；**L4 级敏感财务字段**，需按角色权限脱敏展示 |
| `deposit_fen` | 押金（分） | `BIGINT` | `int` | 否 | `0` | L3 | 整数分存储；`CHECK (deposit_fen >= 0)` |
| `rent_free_days` | 免租期（天） | `INTEGER` | `int` | 否 | `0` | L3 | 免租天数，非负整数；`CHECK (rent_free_days >= 0)` |
| `renewal_intent` | 续约意向 | `VARCHAR(32)` | `str` | 否 | `'未知'` | L2 | 枚举：`未知` / `有意续约` / `不续约` |
| `renewal_task_flags` | 续约任务生成标记 | `JSONB` | `dict` | 否 | `{"t60_generated": false, "t30_generated": false}` | L1 | 记录到期前 60 天（`T-60d`）与到期前 30 天（`T-30d`）续约任务生成状态，用于幂等去重 |
| `terminate_date` | 退租日期 | `DATE` | `datetime.date \| None` | 是 | `NULL` | L2 | 实际退租生效日期；当 `status = '已退租'` 时必填 |
| `terminate_reason_tag` | 退租原因 | `VARCHAR(64)` | `str \| None` | 是 | `NULL` | L2 | 引用统一标签字典中的**流失原因标签**（`churn_reason`）；当 `status = '已退租'` 时必填 |
| `status` | 租约状态 | `VARCHAR(32)` | `str` | 否 | `'待起租'` | L2 | 枚举（共 5 个）：`待起租` / `履约中` / `即将到期` / `已续约` / `已退租` |

---

## 4. 复合结构字段规范（JSONB）

### 4.1 `space_units`（空间单元或工位清单）

记录本租约所包含的空间单元或工位集合，需至少包含 1 个单元，且每个元素必须携带唯一的 `space_unit_id` 用于排他占用校验。

```json
[
  {
    "space_unit_id": "11111111-1111-4111-8111-111111111101",
    "unit_code": "A-03-12",
    "unit_type": "workstation",
    "area_sqm": 4.5
  },
  {
    "space_unit_id": "11111111-1111-4111-8111-111111111102",
    "unit_code": "A-03-13",
    "unit_type": "workstation",
    "area_sqm": 4.5
  }
]
```

> **说明**：若后续数据库层使用 PostgreSQL `EXCLUDE USING gist` 强制排他约束，建议同步维护关联子表 `lease_space_units(lease_id, space_unit_id, org_id, site_id, period_daterange, is_active)`，由应用层或触发器与 `space_units` JSONB 保持强一致（详见 [lease_lifecycle_and_constraints.md](lease_lifecycle_and_constraints.md)）。

### 4.2 `renewal_task_flags`（续约任务生成标记）

用于记录到期前 60 天（`T-60d`）与到期前 30 天（`T-30d`）两次续约任务的幂等生成状态，防止定时任务重复建单。

```json
{
  "t60_generated": true,
  "t60_generated_at": "2026-08-01T02:00:00Z",
  "t60_task_id": "22222222-2222-4222-8222-222222222260",
  "t30_generated": false,
  "t30_generated_at": null,
  "t30_task_id": null
}
```

---

## 5. 枚举字典（Enumerations）

### 5.1 `status`（租约状态）

| 枚举值 | 语义说明 | 是否终态 | 是否占用工位（有效租约） |
| :--- | :--- | :--- | :--- |
| `待起租` | 租约已签署创建，尚未到达起租日 `start_date` | 否 | 是（已锁定未来时段资源） |
| `履约中` | 已到达起租日，租约正常履行中，且尚未进入到期前 60 天窗口 | 否 | 是 |
| `即将到期` | 已进入到期前窗口（如 `T-60d` 至 `end_date`），待确认续约或退租 | 否 | 是 |
| `已续约` | 本租约已完成续约交接（关联新租约或续签生效），本周期结束 | **是** | 否（原周期已结束，由新租约承接后续时段） |
| `已退租` | 租约已正常到期退租或提前解约退租，释放工位资源 | **是** | 否（释放后续时段资源） |

### 5.2 `renewal_intent`（续约意向）

| 枚举值 | 语义说明 | 默认值 |
| :--- | :--- | :--- |
| `未知` | 尚未联系或租户尚未明确表态 | 是 |
| `有意续约` | 租户明确表示有续约意愿，进入续约报价/合同流程 | 否 |
| `不续约` | 租户明确表示到期后不再续租，需提前准备退租与招商释放 | 否 |

---

## 6. 数据安全分级与金额约定

- **金额存储**：`monthly_rent_fen` 与 `deposit_fen` 均以**分（`BIGINT` 整数）**存储，例如月租金 `12,000.00` 元存为 `1200000`。前端展示时再做 `/ 100` 格式化。
- **L4 敏感级保护**：`monthly_rent_fen` 标注为 **L4（核心商业机密/财务数据）**。API 响应与日志脱敏需遵循最小权限原则：仅招商负责人、财务及管理员角色可读取明文金额；普通运营或外部接口应返回脱敏掩码或省略该字段，且严禁将 L4 字段明文写入系统审计日志。

---

## 7. 外部对象引用与接口桩（Dependency Stubs）

本工单无前置强阻塞依赖，以下关联对象在集成阶段对接对应工单接口，当前以字段引用与接口桩规范定义：

| 本表字段 | 目标对象 | 对接说明 |
| :--- | :--- | :--- |
| `tenant_company_id` | 会员企业（`company`） | 校验企业存在性及状态，查询企业名称与主联系人 |
| `contract_id` | 合同（`contract`） | 关联合同编号、签署状态与合同附件 |
| `space_units[].space_unit_id` | 空间单元/工位（`space_unit`） | 校验工位存在性、所属 `site_id` 及面积信息 |
| `terminate_reason_tag` | 标签字典（`tag` · 流失原因） | 校验标签属于 `churn_reason` 分类且处于启用状态 |
