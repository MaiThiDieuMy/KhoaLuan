"""Add evidence-bound crop profiles, stages, requirements and practices."""

from alembic import op
import sqlalchemy as sa


revision = "20261115_08"
down_revision = "20261114_07"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "crop_profiles",
        sa.Column("crop_id", sa.String(64), primary_key=True),
        sa.Column("name_vi", sa.String(120), nullable=False),
        sa.Column("scientific_name", sa.String(180), nullable=False),
        sa.Column("aliases", sa.JSON(), nullable=False),
        sa.Column("cultivation_systems", sa.JSON(), nullable=False),
        sa.Column("propagation_methods", sa.JSON(), nullable=False),
        sa.Column("varieties", sa.JSON(), nullable=False),
        sa.Column("reference_notes", sa.JSON(), nullable=False),
    )
    profiles = sa.table("crop_profiles", *[
        sa.column(name, kind) for name, kind in (
            ("crop_id", sa.String), ("name_vi", sa.String), ("scientific_name", sa.String),
            ("aliases", sa.JSON), ("cultivation_systems", sa.JSON), ("propagation_methods", sa.JSON),
            ("varieties", sa.JSON), ("reference_notes", sa.JSON),
        )
    ])
    op.bulk_insert(profiles, [
        dict(crop_id="cai_xanh", name_vi="Cải xanh", scientific_name="Brassica juncea", aliases=["cải bẹ xanh", "cải canh"], cultivation_systems=["upland"], propagation_methods=[], varieties=[], reference_notes={"identity_source": "configs/crops.yaml"}),
        dict(crop_id="xa_lach", name_vi="Xà lách", scientific_name="Lactuca sativa", aliases=["rau xà lách"], cultivation_systems=["upland"], propagation_methods=[], varieties=["leaf", "head"], reference_notes={"identity_source": "configs/crops.yaml", "variant_note": "Leaf and head types require separate practice evidence."}),
        dict(crop_id="rau_muong", name_vi="Rau muống", scientific_name="Ipomoea aquatica", aliases=[], cultivation_systems=["upland", "aquatic"], propagation_methods=["seed", "cutting"], varieties=[], reference_notes={"identity_source": "configs/crops.yaml", "scope_note": "Published V2 facts currently cover upland only."}),
        dict(crop_id="ngo", name_vi="Ngò rí", scientific_name="Coriandrum sativum", aliases=["rau mùi", "ngò"], cultivation_systems=[], propagation_methods=[], varieties=[], reference_notes={"identity_source": "configs/crops.yaml", "excludes": "ngò gai / Eryngium foetidum"}),
        dict(crop_id="cai_cuc", name_vi="Cải cúc", scientific_name="Glebionis coronaria", aliases=["tần ô"], cultivation_systems=[], propagation_methods=[], varieties=[], reference_notes={"identity_source": "configs/crops.yaml"}),
    ])
    op.create_table(
        "crop_growth_stages",
        sa.Column("stage_id", sa.String(36), primary_key=True),
        sa.Column("crop_id", sa.String(64), sa.ForeignKey("crop_profiles.crop_id"), nullable=False),
        sa.Column("stage_code", sa.String(48), nullable=False),
        sa.Column("stage_name_vi", sa.String(120), nullable=False),
        sa.Column("description_vi", sa.Text()),
        sa.Column("cultivation_system", sa.String(64)), sa.Column("variety", sa.String(120)),
        sa.Column("age_basis", sa.String(16)), sa.Column("age_min_day", sa.Integer()), sa.Column("age_max_day", sa.Integer()),
        sa.Column("morphological_indicators", sa.JSON(), nullable=False),
        sa.Column("expected_changes", sa.JSON(), nullable=False), sa.Column("uncertainty", sa.Text()),
        sa.Column("evidence_id", sa.String(36), sa.ForeignKey("agro_evidence.evidence_id")),
        sa.Column("source_version_id", sa.String(36), sa.ForeignKey("agro_source_versions.source_version_id")),
        sa.Column("release_id", sa.String(120)), sa.Column("review_status", sa.String(32), nullable=False),
    )
    op.create_index("ix_crop_stages_resolution", "crop_growth_stages", ["crop_id", "cultivation_system", "age_basis", "review_status"])
    op.create_table(
        "crop_environment_requirements",
        sa.Column("requirement_id", sa.String(36), primary_key=True),
        sa.Column("crop_id", sa.String(64), sa.ForeignKey("crop_profiles.crop_id"), nullable=False),
        sa.Column("stage_id", sa.String(36), sa.ForeignKey("crop_growth_stages.stage_id")),
        sa.Column("cultivation_system", sa.String(64)), sa.Column("variety", sa.String(120)),
        sa.Column("metric", sa.String(64), nullable=False), sa.Column("value_min", sa.Float()), sa.Column("value_max", sa.Float()),
        sa.Column("unit", sa.String(32), nullable=False), sa.Column("statistic", sa.String(64), nullable=False),
        sa.Column("temporal_basis", sa.String(64), nullable=False), sa.Column("exposure_duration_hours", sa.Float()),
        sa.Column("measurement_height_m", sa.Float()), sa.Column("reference_kind", sa.String(32), nullable=False),
        sa.Column("applicability_conditions", sa.JSON(), nullable=False), sa.Column("evidence_kind", sa.String(64)),
        sa.Column("evidence_id", sa.String(36), sa.ForeignKey("agro_evidence.evidence_id")),
        sa.Column("source_version_id", sa.String(36), sa.ForeignKey("agro_source_versions.source_version_id")),
        sa.Column("release_id", sa.String(120)), sa.Column("review_status", sa.String(32), nullable=False),
    )
    op.create_index("ix_crop_requirements_scope", "crop_environment_requirements", ["crop_id", "metric", "review_status", "release_id"])
    op.create_table(
        "crop_care_practices",
        sa.Column("practice_id", sa.String(36), primary_key=True),
        sa.Column("crop_id", sa.String(64), sa.ForeignKey("crop_profiles.crop_id"), nullable=False),
        sa.Column("stage_id", sa.String(36), sa.ForeignKey("crop_growth_stages.stage_id")),
        sa.Column("cultivation_system", sa.String(64)), sa.Column("variety", sa.String(120)),
        sa.Column("practice_type", sa.String(64), nullable=False), sa.Column("trigger_type", sa.String(64), nullable=False),
        sa.Column("trigger_conditions", sa.JSON(), nullable=False), sa.Column("recommended_action", sa.Text(), nullable=False),
        sa.Column("application_method", sa.Text()), sa.Column("timing", sa.String(120)), sa.Column("frequency", sa.String(120)),
        sa.Column("dosage_if_verified", sa.JSON()), sa.Column("contraindications", sa.JSON(), nullable=False),
        sa.Column("preconditions", sa.JSON(), nullable=False), sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("risk_level", sa.String(32)), sa.Column("evidence_id", sa.String(36), sa.ForeignKey("agro_evidence.evidence_id")),
        sa.Column("source_version_id", sa.String(36), sa.ForeignKey("agro_source_versions.source_version_id")),
        sa.Column("release_id", sa.String(120)), sa.Column("review_status", sa.String(32), nullable=False),
    )
    op.create_index("ix_crop_practices_scope", "crop_care_practices", ["crop_id", "practice_type", "review_status", "release_id"])


def downgrade() -> None:
    op.drop_index("ix_crop_practices_scope", table_name="crop_care_practices")
    op.drop_table("crop_care_practices")
    op.drop_index("ix_crop_requirements_scope", table_name="crop_environment_requirements")
    op.drop_table("crop_environment_requirements")
    op.drop_index("ix_crop_stages_resolution", table_name="crop_growth_stages")
    op.drop_table("crop_growth_stages")
    op.drop_table("crop_profiles")
