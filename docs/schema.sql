-- SQLite schema from sqlite_schema after `python -m alembic upgrade head`
-- against an empty database (revision 0008_profile_facts).
-- DDL only: no records, including no Alembic version row. Apply migrations
-- to initialize or upgrade the application database.
PRAGMA foreign_keys = ON;

-- Alembic tracks the applied migration revision here.
CREATE TABLE alembic_version (
    version_num VARCHAR(32) NOT NULL,
    CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)
);

-- Discovery request, provenance, phase status, settings and warnings.
CREATE TABLE "runs" (
    id VARCHAR(36) NOT NULL,
    phrase VARCHAR(200) NOT NULL,
    data_source VARCHAR(64) NOT NULL,
    mode VARCHAR(8) NOT NULL,
    status VARCHAR(24) NOT NULL,
    stage INTEGER NOT NULL,
    warnings_json JSON NOT NULL,
    config_json JSON NOT NULL,
    created_at DATETIME NOT NULL,
    finished_at DATETIME,
    stage_statuses JSON DEFAULT '{}' NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_runs_test_data_source CHECK ((mode = 'test') = (data_source = 'LABELED_TEST_DATASET')),
    CONSTRAINT ck_runs_mode CHECK (mode IN ('api', 'supplied', 'test'))
);

-- One canonical post URL per run. Source totals are nullable; an interrupted
-- retrieval can be unverified even when the retrieved count equals the total.
CREATE TABLE "posts" (
    id VARCHAR(36) NOT NULL,
    run_id VARCHAR(36) NOT NULL,
    url TEXT NOT NULL,
    author_name VARCHAR NOT NULL,
    posted_at DATETIME,
    snippet VARCHAR(300) NOT NULL,
    provider_ref VARCHAR,
    phrase_match VARCHAR(14) NOT NULL,
    comment_count_reported INTEGER,
    comments_retrieved INTEGER NOT NULL,
    author_headline VARCHAR(300),
    comment_retrieval_unverified BOOLEAN DEFAULT '0' NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_posts_run_url UNIQUE (run_id, url),
    CONSTRAINT ck_posts_snippet_length CHECK (instr(snippet, char(0)) = 0 AND length(snippet) <= 300),
    CONSTRAINT uq_posts_run_id UNIQUE (run_id, id),
    CONSTRAINT ck_posts_phrase_match CHECK (phrase_match IN ('exact', 'variant', 'tokens_all', 'tokens_partial', 'none')),
    FOREIGN KEY(run_id) REFERENCES runs (id) ON DELETE CASCADE
);
CREATE INDEX ix_posts_run_id ON posts (run_id);

-- One identity per run. Unsupported facts, unrun analysis, and historical
-- methods that were never recorded may be NULL.
CREATE TABLE commenters (
    id VARCHAR(36) NOT NULL,
    run_id VARCHAR(36) NOT NULL,
    identity_key VARCHAR NOT NULL,
    profile_url TEXT,
    provider_profile_id VARCHAR,
    display_name VARCHAR NOT NULL,
    headline TEXT,
    role VARCHAR,
    organization VARCHAR,
    location VARCHAR,
    persona_label VARCHAR,
    signals_json JSON NOT NULL,
    evidence_json JSON NOT NULL,
    embedding_similarity FLOAT,
    llm_persona_score FLOAT,
    role_confidence FLOAT,
    multi_school_level INTEGER,
    comment_substance FLOAT,
    persona_fit FLOAT,
    multi_school_reach FLOAT,
    engagement_depth FLOAT,
    total_score FLOAT,
    rank INTEGER,
    explanation TEXT,
    weak_identity BOOLEAN NOT NULL,
    needs_review BOOLEAN NOT NULL,
    is_test_record BOOLEAN NOT NULL,
    best_anchor VARCHAR,
    input_hash VARCHAR(64),
    uncertainty_notes TEXT,
    analysis_method VARCHAR(16),
    profile_facts_json JSON,
    PRIMARY KEY (id),
    CONSTRAINT uq_commenters_run_identity UNIQUE (run_id, identity_key),
    CONSTRAINT uq_commenters_run_id UNIQUE (run_id, id),
    FOREIGN KEY(run_id) REFERENCES runs (id) ON DELETE CASCADE
);
CREATE INDEX ix_commenters_run_id ON commenters (run_id);
CREATE INDEX ix_commenters_total_score ON commenters (total_score);

-- One link per retained comment. Composite foreign keys prevent cross-run
-- links; the pipeline also checks that every commenter has a link.
CREATE TABLE post_comment_links (
    id VARCHAR(36) NOT NULL,
    run_id VARCHAR(36) NOT NULL,
    post_id VARCHAR(36) NOT NULL,
    commenter_id VARCHAR(36) NOT NULL,
    comment_excerpt VARCHAR(280) NOT NULL,
    commented_at DATETIME,
    comment_hash VARCHAR(64) NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT fk_links_run_post FOREIGN KEY(run_id, post_id) REFERENCES posts (run_id, id) ON DELETE CASCADE,
    CONSTRAINT fk_links_run_commenter FOREIGN KEY(run_id, commenter_id) REFERENCES commenters (run_id, id) ON DELETE CASCADE,
    CONSTRAINT uq_links_comment UNIQUE (post_id, commenter_id, comment_hash),
    CONSTRAINT ck_links_excerpt_length CHECK (instr(comment_excerpt, char(0)) = 0 AND length(comment_excerpt) <= 280),
    FOREIGN KEY(run_id) REFERENCES runs (id) ON DELETE CASCADE
);
CREATE INDEX ix_post_comment_links_commenter_id ON post_comment_links (commenter_id);
CREATE INDEX ix_post_comment_links_run_id ON post_comment_links (run_id);

-- Validated model results keyed by run and content hash; purged with the run.
CREATE TABLE llm_cache (
    run_id VARCHAR(36) NOT NULL,
    "key" VARCHAR(64) NOT NULL,
    payload JSON NOT NULL,
    PRIMARY KEY (run_id, "key"),
    FOREIGN KEY(run_id) REFERENCES runs (id) ON DELETE CASCADE
);
