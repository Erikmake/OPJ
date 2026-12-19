"""Revisor de cumplimiento, consultas/ventas por video, fichas del guionista e incidentes de cuentas.

Revision ID: fff40f65acf6
Revises: 74d16e91ccec
Create Date: 2026-12-10 00:53:01.310866
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = 'fff40f65acf6'
down_revision = '74d16e91ccec'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('script_cards',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('code', sa.String(length=32), nullable=False),
    sa.Column('session_date', sa.String(length=10), nullable=True),
    sa.Column('topic', sa.String(length=32), nullable=False),
    sa.Column('hook', sa.Text(), nullable=False),
    sa.Column('alt_hook', sa.Text(), nullable=True),
    sa.Column('points', sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql'), nullable=False),
    sa.Column('story_ref', sa.String(length=200), nullable=True),
    sa.Column('closing', sa.Text(), nullable=True),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('code')
    )
    with op.batch_alter_table('script_cards', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_script_cards_topic'), ['topic'], unique=False)

    op.create_table('account_incidents',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('account_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sa.String(length=32), nullable=False),
    sa.Column('detail', sa.Text(), nullable=False),
    sa.Column('clip_id', sa.Uuid(), nullable=True),
    sa.Column('occurred_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('resolved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['clip_id'], ['clips.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('account_incidents', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_account_incidents_account_id'), ['account_id'], unique=False)

    op.create_table('leads',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('publishing_job_id', sa.Uuid(), nullable=True),
    sa.Column('clip_id', sa.Uuid(), nullable=True),
    sa.Column('account_id', sa.Uuid(), nullable=True),
    sa.Column('tracking_code', sa.String(length=16), nullable=True),
    sa.Column('channel', sa.String(length=32), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('product', sa.String(length=64), nullable=True),
    sa.Column('amount_clp', sa.BigInteger(), nullable=True),
    sa.Column('note', sa.Text(), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['account_id'], ['accounts.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['clip_id'], ['clips.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['publishing_job_id'], ['publishing_jobs.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('leads', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_leads_clip_id'), ['clip_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_leads_publishing_job_id'), ['publishing_job_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_leads_received_at'), ['received_at'], unique=False)

    with op.batch_alter_table('clips', schema=None) as batch_op:
        batch_op.add_column(sa.Column('script_card_id', sa.Uuid(), nullable=True))
        batch_op.create_index(batch_op.f('ix_clips_script_card_id'), ['script_card_id'], unique=False)
        batch_op.create_foreign_key('fk_clips_script_card_id', 'script_cards', ['script_card_id'], ['id'], ondelete='SET NULL')

    with op.batch_alter_table('publishing_jobs', schema=None) as batch_op:
        batch_op.add_column(sa.Column('tracking_code', sa.String(length=16), nullable=True))
        batch_op.create_unique_constraint('uq_publishing_jobs_tracking_code', ['tracking_code'])



def downgrade() -> None:
    with op.batch_alter_table('publishing_jobs', schema=None) as batch_op:
        batch_op.drop_constraint('uq_publishing_jobs_tracking_code', type_='unique')
        batch_op.drop_column('tracking_code')

    with op.batch_alter_table('clips', schema=None) as batch_op:
        batch_op.drop_constraint('fk_clips_script_card_id', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_clips_script_card_id'))
        batch_op.drop_column('script_card_id')

    with op.batch_alter_table('leads', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_leads_received_at'))
        batch_op.drop_index(batch_op.f('ix_leads_publishing_job_id'))
        batch_op.drop_index(batch_op.f('ix_leads_clip_id'))

    op.drop_table('leads')
    with op.batch_alter_table('account_incidents', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_account_incidents_account_id'))

    op.drop_table('account_incidents')
    with op.batch_alter_table('script_cards', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_script_cards_topic'))

    op.drop_table('script_cards')
