BEGIN;

CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL, 
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Running upgrade  -> 3c10a7b30e35

CREATE TABLE accounts (
    id UUID NOT NULL, 
    platform VARCHAR(32) NOT NULL, 
    account_name VARCHAR(200) NOT NULL, 
    platform_account_id VARCHAR(200), 
    enabled BOOLEAN NOT NULL, 
    auto_publish_enabled BOOLEAN NOT NULL, 
    timezone VARCHAR(64) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_account_platform_id UNIQUE (platform, platform_account_id)
);

CREATE INDEX ix_accounts_platform ON accounts (platform);

CREATE TABLE audit_events (
    id UUID NOT NULL, 
    action VARCHAR(64) NOT NULL, 
    entity VARCHAR(64) NOT NULL, 
    entity_id VARCHAR(64), 
    details JSONB, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id)
);

CREATE INDEX ix_audit_events_action ON audit_events (action);

CREATE INDEX ix_audit_events_created_at ON audit_events (created_at);

CREATE TABLE content_experiments (
    id UUID NOT NULL, 
    experiment_name VARCHAR(200) NOT NULL, 
    hypothesis TEXT NOT NULL, 
    variable_tested VARCHAR(200) NOT NULL, 
    start_date TIMESTAMP WITH TIME ZONE, 
    end_date TIMESTAMP WITH TIME ZONE, 
    result JSONB, 
    conclusion TEXT, 
    PRIMARY KEY (id)
);

CREATE TABLE creative_rules (
    id UUID NOT NULL, 
    category VARCHAR(64) NOT NULL, 
    rule TEXT NOT NULL, 
    feature_key VARCHAR(200), 
    evidence JSONB, 
    confidence FLOAT, 
    sample_size INTEGER NOT NULL, 
    status VARCHAR(32) NOT NULL, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (feature_key)
);

CREATE INDEX ix_creative_rules_category ON creative_rules (category);

CREATE TABLE jobs (
    id UUID NOT NULL, 
    kind VARCHAR(64) NOT NULL, 
    payload JSONB NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    attempts INTEGER NOT NULL, 
    max_attempts INTEGER NOT NULL, 
    run_after TIMESTAMP WITH TIME ZONE NOT NULL, 
    locked_at TIMESTAMP WITH TIME ZONE, 
    last_error TEXT, 
    dedupe_key VARCHAR(200), 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (dedupe_key)
);

CREATE INDEX ix_jobs_kind ON jobs (kind);

CREATE INDEX ix_jobs_pick ON jobs (status, run_after);

CREATE TABLE prompt_versions (
    id UUID NOT NULL, 
    director VARCHAR(64) NOT NULL, 
    version INTEGER NOT NULL, 
    prompt_content TEXT NOT NULL, 
    content_hash VARCHAR(64) NOT NULL, 
    change_reason TEXT, 
    status VARCHAR(16) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT uq_prompt_version UNIQUE (director, version)
);

CREATE INDEX ix_prompt_versions_director ON prompt_versions (director);

CREATE TABLE recordings (
    id UUID NOT NULL, 
    original_filename VARCHAR(500) NOT NULL, 
    storage_key VARCHAR(500), 
    duration FLOAT, 
    file_size BIGINT, 
    width INTEGER, 
    height INTEGER, 
    upload_date TIMESTAMP WITH TIME ZONE NOT NULL, 
    status VARCHAR(32) NOT NULL, 
    error_message TEXT, 
    retention_until TIMESTAMP WITH TIME ZONE, 
    file_deleted_at TIMESTAMP WITH TIME ZONE, 
    PRIMARY KEY (id)
);

CREATE INDEX ix_recordings_retention_until ON recordings (retention_until);

CREATE INDEX ix_recordings_status ON recordings (status);

CREATE TABLE creative_briefs (
    id UUID NOT NULL, 
    recording_id UUID NOT NULL, 
    director VARCHAR(64) NOT NULL, 
    subject TEXT, 
    central_idea TEXT, 
    target_audience TEXT, 
    hook TEXT, 
    editorial_decision TEXT, 
    reasoning TEXT, 
    provider VARCHAR(64), 
    prompt_version_id UUID, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(prompt_version_id) REFERENCES prompt_versions (id), 
    FOREIGN KEY(recording_id) REFERENCES recordings (id) ON DELETE CASCADE
);

CREATE INDEX ix_creative_briefs_director ON creative_briefs (director);

CREATE INDEX ix_creative_briefs_recording_id ON creative_briefs (recording_id);

CREATE TABLE oauth_credentials (
    id UUID NOT NULL, 
    account_id UUID NOT NULL, 
    encrypted_access_token TEXT NOT NULL, 
    encrypted_refresh_token TEXT, 
    expires_at TIMESTAMP WITH TIME ZONE, 
    refresh_expires_at TIMESTAMP WITH TIME ZONE, 
    scopes TEXT, 
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE
);

CREATE INDEX ix_oauth_credentials_account_id ON oauth_credentials (account_id);

CREATE TABLE transcripts (
    id UUID NOT NULL, 
    recording_id UUID NOT NULL, 
    full_text TEXT NOT NULL, 
    segments_json JSONB NOT NULL, 
    language VARCHAR(8) NOT NULL, 
    provider VARCHAR(64), 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(recording_id) REFERENCES recordings (id) ON DELETE CASCADE
);

CREATE INDEX ix_transcripts_recording_id ON transcripts (recording_id);

CREATE TABLE clips (
    id UUID NOT NULL, 
    recording_id UUID NOT NULL, 
    transcript_id UUID, 
    brief_id UUID, 
    start_time FLOAT NOT NULL, 
    end_time FLOAT NOT NULL, 
    duration FLOAT, 
    selected_text TEXT NOT NULL, 
    hook TEXT, 
    topic VARCHAR(200), 
    hook_type VARCHAR(64), 
    narrative_structure VARCHAR(64), 
    director VARCHAR(64), 
    editing_style VARCHAR(64), 
    storage_key VARCHAR(500), 
    thumbnail_key VARCHAR(500), 
    qc_report JSONB, 
    status VARCHAR(32) NOT NULL, 
    file_deleted_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(brief_id) REFERENCES creative_briefs (id), 
    FOREIGN KEY(recording_id) REFERENCES recordings (id) ON DELETE CASCADE, 
    FOREIGN KEY(transcript_id) REFERENCES transcripts (id)
);

CREATE INDEX ix_clips_director ON clips (director);

CREATE INDEX ix_clips_recording_id ON clips (recording_id);

CREATE INDEX ix_clips_status ON clips (status);

CREATE TABLE cost_events (
    id UUID NOT NULL, 
    recording_id UUID, 
    clip_id UUID, 
    account_id UUID, 
    service VARCHAR(64) NOT NULL, 
    operation VARCHAR(64) NOT NULL, 
    quantity FLOAT NOT NULL, 
    unit VARCHAR(32) NOT NULL, 
    estimated_cost_usd FLOAT NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE SET NULL, 
    FOREIGN KEY(clip_id) REFERENCES clips (id) ON DELETE SET NULL, 
    FOREIGN KEY(recording_id) REFERENCES recordings (id) ON DELETE SET NULL
);

CREATE INDEX ix_cost_events_created_at ON cost_events (created_at);

CREATE INDEX ix_cost_events_recording_id ON cost_events (recording_id);

CREATE INDEX ix_cost_events_service ON cost_events (service);

CREATE TABLE processing_runs (
    id UUID NOT NULL, 
    recording_id UUID, 
    clip_id UUID, 
    stage VARCHAR(64) NOT NULL, 
    started_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    finished_at TIMESTAMP WITH TIME ZONE, 
    status VARCHAR(32) NOT NULL, 
    error_message TEXT, 
    PRIMARY KEY (id), 
    FOREIGN KEY(clip_id) REFERENCES clips (id) ON DELETE CASCADE, 
    FOREIGN KEY(recording_id) REFERENCES recordings (id) ON DELETE CASCADE
);

CREATE INDEX ix_processing_runs_recording_id ON processing_runs (recording_id);

CREATE TABLE scripts (
    id UUID NOT NULL, 
    clip_id UUID NOT NULL, 
    title VARCHAR(300) NOT NULL, 
    description TEXT NOT NULL, 
    hashtags JSONB NOT NULL, 
    spoken_script TEXT, 
    platform VARCHAR(32) NOT NULL, 
    version INTEGER NOT NULL, 
    edited_by_human BOOLEAN NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(clip_id) REFERENCES clips (id) ON DELETE CASCADE, 
    CONSTRAINT uq_script_version UNIQUE (clip_id, platform, version)
);

CREATE INDEX ix_scripts_clip_id ON scripts (clip_id);

CREATE TABLE publishing_jobs (
    id UUID NOT NULL, 
    clip_id UUID NOT NULL, 
    account_id UUID NOT NULL, 
    script_id UUID, 
    scheduled_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    approval_status VARCHAR(32) NOT NULL, 
    approved_at TIMESTAMP WITH TIME ZONE, 
    publishing_status VARCHAR(32) NOT NULL, 
    idempotency_key VARCHAR(200) NOT NULL, 
    platform_publish_id VARCHAR(200), 
    privacy_level VARCHAR(64), 
    retry_count INTEGER NOT NULL, 
    locked_at TIMESTAMP WITH TIME ZONE, 
    error_message TEXT, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(account_id) REFERENCES accounts (id), 
    FOREIGN KEY(clip_id) REFERENCES clips (id) ON DELETE CASCADE, 
    FOREIGN KEY(script_id) REFERENCES scripts (id), 
    UNIQUE (idempotency_key)
);

CREATE INDEX ix_publishing_jobs_account_id ON publishing_jobs (account_id);

CREATE INDEX ix_publishing_jobs_clip_id ON publishing_jobs (clip_id);

CREATE INDEX ix_publishing_jobs_publishing_status ON publishing_jobs (publishing_status);

CREATE INDEX ix_publishing_jobs_scheduled_at ON publishing_jobs (scheduled_at);

CREATE TABLE publications (
    id UUID NOT NULL, 
    publishing_job_id UUID NOT NULL, 
    account_id UUID NOT NULL, 
    clip_id UUID NOT NULL, 
    platform VARCHAR(32) NOT NULL, 
    platform_post_id VARCHAR(200), 
    published_url TEXT, 
    published_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    simulated BOOLEAN NOT NULL, 
    status VARCHAR(32) NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(account_id) REFERENCES accounts (id), 
    FOREIGN KEY(clip_id) REFERENCES clips (id), 
    FOREIGN KEY(publishing_job_id) REFERENCES publishing_jobs (id), 
    UNIQUE (publishing_job_id)
);

CREATE INDEX ix_publications_account_id ON publications (account_id);

CREATE INDEX ix_publications_clip_id ON publications (clip_id);

CREATE INDEX ix_publications_platform ON publications (platform);

CREATE INDEX ix_publications_platform_post_id ON publications (platform_post_id);

CREATE INDEX ix_publications_published_at ON publications (published_at);

CREATE TABLE metric_snapshots (
    id UUID NOT NULL, 
    publication_id UUID NOT NULL, 
    checkpoint VARCHAR(16), 
    captured_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    views BIGINT, 
    likes BIGINT, 
    comments BIGINT, 
    shares BIGINT, 
    saves BIGINT, 
    reach BIGINT, 
    impressions BIGINT, 
    average_watch_time FLOAT, 
    completion_rate FLOAT, 
    followers_gained BIGINT, 
    raw_metrics_json JSONB, 
    PRIMARY KEY (id), 
    FOREIGN KEY(publication_id) REFERENCES publications (id) ON DELETE CASCADE, 
    CONSTRAINT uq_snapshot_checkpoint UNIQUE (publication_id, checkpoint)
);

CREATE INDEX ix_metric_snapshots_publication_id ON metric_snapshots (publication_id);

CREATE INDEX ix_snapshot_captured ON metric_snapshots (captured_at);

INSERT INTO alembic_version (version_num) VALUES ('3c10a7b30e35') RETURNING alembic_version.version_num;

-- Running upgrade 3c10a7b30e35 -> 74d16e91ccec

ALTER TABLE accounts ADD COLUMN publish_method VARCHAR(16) DEFAULT 'assisted' NOT NULL;

ALTER TABLE publications ADD COLUMN manual BOOLEAN DEFAULT false NOT NULL;

ALTER TABLE publishing_jobs ADD COLUMN notified_at TIMESTAMP WITH TIME ZONE;

UPDATE alembic_version SET version_num='74d16e91ccec' WHERE alembic_version.version_num = '3c10a7b30e35';

-- Running upgrade 74d16e91ccec -> fff40f65acf6

CREATE TABLE script_cards (
    id UUID NOT NULL, 
    code VARCHAR(32) NOT NULL, 
    session_date VARCHAR(10), 
    topic VARCHAR(32) NOT NULL, 
    hook TEXT NOT NULL, 
    alt_hook TEXT, 
    points JSONB NOT NULL, 
    story_ref VARCHAR(200), 
    closing TEXT, 
    status VARCHAR(16) NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    UNIQUE (code)
);

CREATE INDEX ix_script_cards_topic ON script_cards (topic);

CREATE TABLE account_incidents (
    id UUID NOT NULL, 
    account_id UUID NOT NULL, 
    kind VARCHAR(32) NOT NULL, 
    detail TEXT NOT NULL, 
    clip_id UUID, 
    occurred_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    resolved_at TIMESTAMP WITH TIME ZONE, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE CASCADE, 
    FOREIGN KEY(clip_id) REFERENCES clips (id) ON DELETE SET NULL
);

CREATE INDEX ix_account_incidents_account_id ON account_incidents (account_id);

CREATE TABLE leads (
    id UUID NOT NULL, 
    publishing_job_id UUID, 
    clip_id UUID, 
    account_id UUID, 
    tracking_code VARCHAR(16), 
    channel VARCHAR(32) NOT NULL, 
    status VARCHAR(16) NOT NULL, 
    product VARCHAR(64), 
    amount_clp BIGINT, 
    note TEXT NOT NULL, 
    received_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
    PRIMARY KEY (id), 
    FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE SET NULL, 
    FOREIGN KEY(clip_id) REFERENCES clips (id) ON DELETE SET NULL, 
    FOREIGN KEY(publishing_job_id) REFERENCES publishing_jobs (id) ON DELETE SET NULL
);

CREATE INDEX ix_leads_clip_id ON leads (clip_id);

CREATE INDEX ix_leads_publishing_job_id ON leads (publishing_job_id);

CREATE INDEX ix_leads_received_at ON leads (received_at);

ALTER TABLE clips ADD COLUMN script_card_id UUID;

CREATE INDEX ix_clips_script_card_id ON clips (script_card_id);

ALTER TABLE clips ADD CONSTRAINT fk_clips_script_card_id FOREIGN KEY(script_card_id) REFERENCES script_cards (id) ON DELETE SET NULL;

ALTER TABLE publishing_jobs ADD COLUMN tracking_code VARCHAR(16);

ALTER TABLE publishing_jobs ADD CONSTRAINT uq_publishing_jobs_tracking_code UNIQUE (tracking_code);

UPDATE alembic_version SET version_num='fff40f65acf6' WHERE alembic_version.version_num = '74d16e91ccec';

COMMIT;

