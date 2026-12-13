"""租约（lease）对象字段字典、状态机与约束规范自动化校验测试。"""

import csv
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT_DIR / "docs"
FIELDS_CSV = DOCS_DIR / "lease_fields.csv"
DATA_DICT_MD = DOCS_DIR / "lease_data_dictionary.md"
LIFECYCLE_MD = DOCS_DIR / "lease_lifecycle_and_constraints.md"

EXPECTED_BASE_FIELDS = {
    "id",
    "org_id",
    "site_id",
    "created_at",
    "created_by",
    "updated_at",
    "deleted_at",
}

EXPECTED_DOMAIN_FIELDS = {
    "lease_no",
    "tenant_company_id",
    "contract_id",
    "space_units",
    "start_date",
    "end_date",
    "monthly_rent_fen",
    "deposit_fen",
    "rent_free_days",
    "renewal_intent",
    "renewal_task_flags",
    "terminate_date",
    "terminate_reason_tag",
    "status",
}

EXPECTED_STATUSES = ("待起租", "履约中", "即将到期", "已续约", "已退租")
EXPECTED_RENEWAL_INTENTS = ("未知", "有意续约", "不续约")


def _load_csv_rows() -> dict[str, dict[str, str]]:
    with FIELDS_CSV.open("r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        return {row["field_name"]: row for row in reader}


def test_required_docs_exist() -> None:
    """确认核心交付文档均存在且非空。"""
    for path in (FIELDS_CSV, DATA_DICT_MD, LIFECYCLE_MD):
        assert path.exists(), f"缺少交付文件: {path.name}"
        assert path.read_text(encoding="utf-8").strip(), f"文件内容为空: {path.name}"


def test_field_completeness_in_csv_and_markdown() -> None:
    """校验 7 个基础字段与 14 个业务域字段在 CSV 和 Markdown 中完整存在。"""
    rows = _load_csv_rows()
    all_expected = EXPECTED_BASE_FIELDS | EXPECTED_DOMAIN_FIELDS
    assert all_expected.issubset(rows.keys()), (
        f"CSV 缺少字段: {sorted(all_expected - set(rows.keys()))}"
    )

    for field in EXPECTED_BASE_FIELDS:
        assert rows[field]["category"] == "base"
    for field in EXPECTED_DOMAIN_FIELDS:
        assert rows[field]["category"] == "domain"

    md_text = DATA_DICT_MD.read_text(encoding="utf-8")
    for field in all_expected:
        assert f"`{field}`" in md_text, f"Markdown 字段字典缺少字段: {field}"


def test_fen_money_fields_use_integer_types_and_l4_sensitivity() -> None:
    """校验金额字段一律以「分」存整数，且月租金标注为 L4 敏感级。"""
    rows = _load_csv_rows()
    for money_field in ("monthly_rent_fen", "deposit_fen"):
        row = rows[money_field]
        assert row["pg_type"] == "BIGINT", f"{money_field} 必须使用 BIGINT"
        assert row["python_type"] == "int", f"{money_field} 必须使用 Python int"
        assert "分" in row["label_zh"] or "分" in row["constraints_and_notes"]

    assert rows["monthly_rent_fen"]["sensitivity_level"] == "L4"
    assert "L4" in DATA_DICT_MD.read_text(encoding="utf-8")


def test_enumerations_completeness() -> None:
    """校验续约意向与租约状态枚举值完整。"""
    rows = _load_csv_rows()
    intent_enum = rows["renewal_intent"]["enum_or_ref"]
    for val in EXPECTED_RENEWAL_INTENTS:
        assert val in intent_enum, f"renewal_intent 缺少枚举值: {val}"

    status_enum = rows["status"]["enum_or_ref"]
    for val in EXPECTED_STATUSES:
        assert val in status_enum, f"status 缺少枚举值: {val}"


def test_acceptance_criterion_1_five_statuses_and_entry_criteria() -> None:
    """验收标准 1：状态 5 个，且写明进入条件与终态约束。"""
    text = LIFECYCLE_MD.read_text(encoding="utf-8")
    for status in EXPECTED_STATUSES:
        assert status in text, f"生命周期文档缺少状态: {status}"
    assert "进入条件" in text
    assert "终态" in text
    assert "已续约" in text and "已退租" in text


def test_acceptance_criterion_2_renewal_task_60d_and_30d() -> None:
    """验收标准 2：写明到期前 60 天与 30 天各生成一次续约任务（含幂等标记）。"""
    text = LIFECYCLE_MD.read_text(encoding="utf-8")
    assert "60 天" in text and "T-60d" in text
    assert "30 天" in text and "T-30d" in text
    assert "各生成一次" in text or "各仅生成一次" in text
    assert "renewal_task_flags" in text
    assert "t60_generated" in text and "t30_generated" in text


def test_acceptance_criterion_3_exclusive_space_unit_occupation() -> None:
    """验收标准 3：写明同一工位同一时段只能属于一份有效租约。"""
    lifecycle_text = LIFECYCLE_MD.read_text(encoding="utf-8")
    dict_text = DATA_DICT_MD.read_text(encoding="utf-8")

    assert "同一工位" in lifecycle_text
    assert "同一时间段" in lifecycle_text or "同一时段" in lifecycle_text
    assert "只能属于一份有效租约" in lifecycle_text
    assert "EXCLUDE USING gist" in lifecycle_text
    assert "start_date" in lifecycle_text and "end_date" in lifecycle_text
    assert "排他占用" in dict_text
