"""qbank governance fields for soft-dedup, variant pool, law status, and paper tiers

Revision ID: 0004_qbank_governance_fields
Revises: 0003_perf_indexes
Create Date: 2026-12-26

Idempotently adds governance columns and partial/lookup indexes on `questions`
and `exam_papers` so soft-folded duplicates, variant pools, deprecated-law flags,
and retired/tiered exam papers work without hard deletes.
"""
from alembic import op

revision = "0004_qbank_governance_fields"
down_revision = "0003_perf_indexes"
branch_labels = None
depends_on = None

_COLUMNS = (
    ("questions", "canonical_id", "INTEGER"),
    ("questions", "source_aliases", "TEXT"),
    ("questions", "variant_group_id", "TEXT"),
    ("questions", "pool_tier", "TEXT DEFAULT 'main'"),
    ("questions", "law_status", "TEXT"),
    ("exam_papers", "merged_into_pid", "INTEGER"),
    ("exam_papers", "tier", "TEXT DEFAULT 'A'"),
)

_INDEXES = (
    ("questions", "CREATE INDEX IF NOT EXISTS idx_q_canonical ON questions(canonical_id) WHERE canonical_id IS NOT NULL"),
    (
        "questions",
        "CREATE INDEX IF NOT EXISTS idx_q_variant_group ON questions(variant_group_id, disabled) "
        "WHERE variant_group_id IS NOT NULL",
    ),
    (
        "questions",
        "CREATE INDEX IF NOT EXISTS idx_q_pool_tier ON questions(id, pool_tier) "
        "WHERE disabled=0 AND pool_tier IS NOT NULL AND pool_tier!='main'",
    ),
    ("exam_papers", "CREATE INDEX IF NOT EXISTS idx_ep_tier ON exam_papers(kind, tier, year, region)"),
)


def upgrade() -> None:
    conn = op.get_bind()
    tables = {
        r[0]
        for r in conn.exec_driver_sql("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    cols_by_table: dict[str, set[str]] = {}
    for tbl, col, ddl_type in _COLUMNS:
        if tbl not in tables:
            continue
        if tbl not in cols_by_table:
            cols_by_table[tbl] = {
                r[1] for r in conn.exec_driver_sql(f"PRAGMA table_info({tbl})").fetchall()
            }
        if col not in cols_by_table[tbl]:
            op.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} {ddl_type}")
            cols_by_table[tbl].add(col)

    for tbl, ddl in _INDEXES:
        if tbl in tables:
            op.execute(ddl)


def downgrade() -> None:
    for name in ("idx_q_canonical", "idx_q_variant_group", "idx_q_pool_tier", "idx_ep_tier"):
        op.execute(f"DROP INDEX IF EXISTS {name}")
