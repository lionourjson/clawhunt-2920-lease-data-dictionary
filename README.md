# 会员空间平台 · 租约（Lease）对象字段字典与续约节点

本仓库为 **【S1-DD-011】会员空间平台 · 租约对象字段字典与续约节点** 的标准交付物，定义 `lease`（租约）对象的完整数据字段字典、生命周期状态机、续约任务触发节点（`T-60d` / `T-30d`）以及同一工位同时间段排他占用约束。

## 交付物结构

```text
.
├── docs/
│   ├── lease_data_dictionary.md           # 租约对象字段字典（基础字段 + 业务域字段 + 枚举 + L4分级 + 接口桩）
│   ├── lease_fields.csv                   # 结构化字段字典（CSV，便于自动化校验与脚本导入）
│   └── lease_lifecycle_and_constraints.md # 5状态生命周期、续约任务触发节点与工位排他占用约束
├── tests/
│   └── test_lease_dictionary.py           # 字段完整性、整数分类型及3项验收标准自动化测试
├── .gitignore
└── README.md
```

## 核心设计摘要

1. **统一技术约定对齐**：
   - 包含全部 7 个统一基础字段：`id(UUID)`、`org_id`、`site_id`、`created_at`、`created_by`、`updated_at`、`deleted_at`（软删除）。
   - 金额字段（`monthly_rent_fen`、`deposit_fen`）一律以**分**存整数（PostgreSQL `BIGINT` / Python `int`），其中 `monthly_rent_fen` 标注为 **L4** 敏感财务字段。
2. **生命周期状态机（5 个状态）**：
   - `待起租`、`履约中`、`即将到期`、`已续约`（终态）、`已退租`（终态），明确各状态进入条件、允许流转与终态不可逆约束。
3. **续约任务触发节点**：
   - 明确到期前 60 天（`T-60d`）与到期前 30 天（`T-30d`）各生成一次续约任务，并通过 `renewal_task_flags` 实现幂等去重。
4. **排他占用约束**：
   - 明确同一工位在同一时间段（`[start_date, end_date]`）内只能属于一份有效租约，提供区间重叠判定公式及 PostgreSQL `EXCLUDE USING gist` 排除约束实现规范。
5. **外部对象对接点（接口桩）**：
   - `tenant_company_id` -> 会员企业（`company`）
   - `contract_id` -> 合同（`contract`）
   - `space_units[].space_unit_id` -> 空间单元/工位（`space_unit`）
   - `terminate_reason_tag` -> 标签字典（`tag.churn_reason` 流失原因标签）

## 运行与测试方法

环境要求：Python 3.11+、`pytest`

```bash
python -m pytest -v
```

### 测试结果

```text
============================= test session starts =============================
collecting ... collected 7 items

tests/test_lease_dictionary.py::test_required_docs_exist PASSED          [ 14%]
tests/test_lease_dictionary.py::test_field_completeness_in_csv_and_markdown PASSED [ 28%]
tests/test_lease_dictionary.py::test_fen_money_fields_use_integer_types_and_l4_sensitivity PASSED [ 42%]
tests/test_lease_dictionary.py::test_enumerations_completeness PASSED    [ 57%]
tests/test_lease_dictionary.py::test_acceptance_criterion_1_five_statuses_and_entry_criteria PASSED [ 71%]
tests/test_lease_dictionary.py::test_acceptance_criterion_2_renewal_task_60d_and_30d PASSED [ 85%]
tests/test_lease_dictionary.py::test_acceptance_criterion_3_exclusive_space_unit_occupation PASSED [100%]

============================== 7 passed in 0.09s ==============================
```
