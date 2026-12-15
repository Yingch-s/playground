CREATE TABLE IF NOT EXISTS users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email text NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash text NOT NULL,
    display_name text NOT NULL,
    role text NOT NULL DEFAULT 'creator' CHECK (role IN ('creator','maintainer')),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash bytea PRIMARY KEY CHECK (octet_length(token_hash) = 32),
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_user_idx ON sessions (user_id);
CREATE INDEX IF NOT EXISTS sessions_expiry_idx ON sessions (expires_at);

CREATE TABLE IF NOT EXISTS auth_attempts (
    bucket bytea PRIMARY KEY,
    attempts integer NOT NULL,
    expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS auth_attempts_expiry_idx ON auth_attempts (expires_at);

CREATE TABLE IF NOT EXISTS oauth_accounts (
    provider text NOT NULL CHECK (provider IN ('github', 'google')),
    subject text NOT NULL,
    user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    linked_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (provider, subject),
    UNIQUE (user_id, provider)
);

CREATE TABLE IF NOT EXISTS idea_drafts (
    user_id uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    prompt text NOT NULL CHECK (char_length(prompt) <= 600),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS games (
    id text PRIMARY KEY CHECK (id ~ '^[a-z0-9-]{1,64}$'),
    title text NOT NULL,
    author text NOT NULL,
    description text NOT NULL,
    tags text[] NOT NULL,
    controls text NOT NULL,
    status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','published','withdrawn')),
    published_version_id text,
    published_at timestamptz,
    CHECK (status <> 'published' OR (published_version_id IS NOT NULL AND published_at IS NOT NULL))
);

CREATE TABLE IF NOT EXISTS game_versions (
    game_id text REFERENCES games(id),
    id text CHECK (id ~ '^[a-z0-9-]{1,64}$'),
    prefix text NOT NULL UNIQUE,
    files jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (game_id, id),
    CHECK (prefix = 'games/' || game_id || '/' || id || '/')
);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'published_version_fk'
        AND conrelid = 'games'::regclass) THEN
        ALTER TABLE games ADD CONSTRAINT published_version_fk
            FOREIGN KEY (id, published_version_id) REFERENCES game_versions(game_id, id);
    END IF;
END $$;

ALTER TABLE game_versions ADD COLUMN IF NOT EXISTS quarantined boolean NOT NULL DEFAULT false;
ALTER TABLE game_versions ADD COLUMN IF NOT EXISTS metadata jsonb NOT NULL DEFAULT '{}';
ALTER TABLE game_versions ADD COLUMN IF NOT EXISTS released_at timestamptz;
ALTER TABLE games ADD COLUMN IF NOT EXISTS revision integer NOT NULL DEFAULT 0;
UPDATE game_versions v SET metadata=jsonb_build_object('title',g.title,'description',g.description,
    'controls',g.controls,'tags',g.tags), released_at=CASE WHEN g.published_version_id=v.id THEN g.published_at END
FROM games g WHERE v.game_id=g.id AND v.metadata='{}';

CREATE OR REPLACE VIEW published_games AS
SELECT g.id, g.title, g.author, g.description, g.tags, g.controls, g.published_at,
       v.id AS version, v.prefix, v.files
FROM games g JOIN game_versions v
  ON (g.id, g.published_version_id) = (v.game_id, v.id)
WHERE g.status = 'published' AND NOT v.quarantined;

ALTER TABLE games ADD COLUMN IF NOT EXISTS owner_id uuid REFERENCES users(id);

CREATE TABLE IF NOT EXISTS assets (
    id uuid PRIMARY KEY,
    owner_id uuid NOT NULL REFERENCES users(id),
    object_key text NOT NULL UNIQUE,
    spec jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (owner_id, id)
);

CREATE TABLE IF NOT EXISTS generation_jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid NOT NULL REFERENCES users(id),
    request_id uuid NOT NULL,
    prompt text NOT NULL CHECK (char_length(prompt) BETWEEN 1 AND 600),
    asset_id uuid,
    retry_of uuid REFERENCES generation_jobs(id),
    status text NOT NULL DEFAULT 'pending',
    step text NOT NULL DEFAULT 'queued',
    events jsonb NOT NULL DEFAULT '[]',
    error text,
    game_id text,
    version_id text,
    evidence jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    completed_at timestamptz,
    UNIQUE (owner_id, request_id),
    FOREIGN KEY (owner_id, asset_id) REFERENCES assets(owner_id, id),
    FOREIGN KEY (game_id, version_id) REFERENCES game_versions(game_id, id),
    CHECK ((status = 'succeeded') = (game_id IS NOT NULL AND version_id IS NOT NULL))
);
ALTER TABLE generation_jobs DROP CONSTRAINT IF EXISTS generation_jobs_status_check;
ALTER TABLE generation_jobs ADD CONSTRAINT generation_jobs_status_check
    CHECK (status IN ('pending','running','succeeded','failed','cancelled'));
CREATE INDEX IF NOT EXISTS jobs_owner_idx ON generation_jobs(owner_id,created_at DESC);
CREATE INDEX IF NOT EXISTS jobs_queue_idx ON generation_jobs(created_at) WHERE status='pending';
CREATE UNIQUE INDEX IF NOT EXISTS jobs_one_active ON generation_jobs(owner_id) WHERE status IN ('pending','running');

CREATE TABLE IF NOT EXISTS preview_grants (
    grant_hash bytea PRIMARY KEY,
    session_hash bytea NOT NULL REFERENCES sessions(token_hash) ON DELETE CASCADE,
    game_id text NOT NULL,
    version_id text NOT NULL,
    expires_at timestamptz NOT NULL,
    FOREIGN KEY (game_id,version_id) REFERENCES game_versions(game_id,id)
);

ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS base_job_id uuid REFERENCES generation_jobs(id);
ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS error_code text;
ALTER TABLE preview_grants ADD COLUMN IF NOT EXISTS revision integer NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS jobs_game_idx ON generation_jobs(game_id,created_at DESC);
CREATE INDEX IF NOT EXISTS jobs_owner_recent ON generation_jobs(owner_id,created_at DESC);
CREATE INDEX IF NOT EXISTS assets_owner_recent ON assets(owner_id,created_at DESC);

ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS is_edit boolean NOT NULL DEFAULT false;
ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS run_id uuid;
ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS lease_until timestamptz;
ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS model_calls integer NOT NULL DEFAULT 0;
ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS checkpoint jsonb;
CREATE INDEX IF NOT EXISTS jobs_expired ON generation_jobs(lease_until) WHERE status='running';

CREATE OR REPLACE VIEW job_activity AS
SELECT j.id,j.owner_id,j.request_id,j.prompt,j.asset_id,j.retry_of,j.status,j.step,j.events,j.error,
       j.game_id,j.version_id,j.evidence,j.created_at,j.started_at,j.completed_at,j.base_job_id,j.error_code,
       round(extract(epoch FROM coalesce(completed_at,now())-created_at))::int AS duration,
       (SELECT sum((e->>'tokens')::bigint) FROM jsonb_array_elements(events) e
        WHERE (e->>'tokens')::bigint>0) AS tokens,j.is_edit,
       CASE WHEN j.status='pending' THEN 1+(SELECT count(*) FROM generation_jobs q
            WHERE q.status='pending' AND (q.created_at,q.id)<(j.created_at,j.id)) END AS queue_position
FROM generation_jobs j;

CREATE TABLE IF NOT EXISTS reports (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    reporter uuid NOT NULL REFERENCES users(id),
    game_id text NOT NULL, version_id text NOT NULL,
    reason text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
    resolved_at timestamptz, resolution text,
    FOREIGN KEY(game_id,version_id) REFERENCES game_versions(game_id,id)
);
CREATE UNIQUE INDEX IF NOT EXISTS reports_open ON reports(reporter,game_id,version_id) WHERE resolved_at IS NULL;
CREATE TABLE IF NOT EXISTS maintenance_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor uuid NOT NULL, action text NOT NULL, reason text NOT NULL,
    game_id text, version_id text, job_id uuid, new_job_id uuid, report_id uuid,
    created_at timestamptz NOT NULL DEFAULT now()
);
