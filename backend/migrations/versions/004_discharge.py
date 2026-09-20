"""Durable discharge source and generation checkpoint, additive only."""
from alembic import op
import sqlalchemy as sa
revision = '004_discharge'
down_revision = '003_specialist'

def upgrade():
    op.create_table('discharge_records',
        sa.Column('encounter_id', sa.String(), sa.ForeignKey('encounters.id'), primary_key=True),
        sa.Column('patient_text', sa.Text(), nullable=True),
        sa.Column('fhir_text', sa.Text(), nullable=True),
        sa.Column('fhir_references', sa.JSON(), nullable=False),
        sa.Column('source_type', sa.String(), nullable=True),
        sa.Column('source_text', sa.Text(), nullable=True),
        sa.Column('source_fingerprint', sa.String(), nullable=True),
        sa.Column('status', sa.String(), nullable=False),
        sa.Column('guide', sa.JSON(), nullable=True),
        sa.Column('error', sa.String(), nullable=True),
        sa.Column('attempt_key', sa.String(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    )

def downgrade():
    op.drop_table('discharge_records')
