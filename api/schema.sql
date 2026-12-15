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

CREATE OR REPLACE VIEW published_games AS
SELECT g.id, g.title, g.author, g.description, g.tags, g.controls, g.published_at,
       v.id AS version, v.prefix, v.files
FROM games g JOIN game_versions v
  ON (g.id, g.published_version_id) = (v.game_id, v.id)
WHERE g.status = 'published';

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
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','running','succeeded','failed')),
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
