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
-- Existing web cookies remain player sessions and can never authorize a console request.
ALTER TABLE sessions ADD COLUMN IF NOT EXISTS scope text NOT NULL DEFAULT 'player'
    CHECK (scope IN ('player','admin'));
CREATE INDEX IF NOT EXISTS sessions_user_idx ON sessions (user_id);
CREATE INDEX IF NOT EXISTS sessions_expiry_idx ON sessions (expires_at);
ALTER TABLE users ADD COLUMN IF NOT EXISTS nickname_confirmed boolean NOT NULL DEFAULT false;
UPDATE users SET display_name='玩家' || left(gen_random_uuid()::text,6)
    WHERE NOT nickname_confirmed AND display_name=left(split_part(email,'@',1),24);

ALTER TABLE users ADD COLUMN IF NOT EXISTS avatar smallint NOT NULL DEFAULT 0 CHECK (avatar BETWEEN 0 AND 6);
ALTER TABLE users ADD COLUMN IF NOT EXISTS portfolio_enabled boolean NOT NULL DEFAULT false;
ALTER TABLE users ADD COLUMN IF NOT EXISTS portfolio_id uuid NOT NULL DEFAULT gen_random_uuid();
CREATE UNIQUE INDEX IF NOT EXISTS unique_portfolio ON users(portfolio_id);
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

ALTER TABLE game_versions ADD COLUMN IF NOT EXISTS restore_root text;
ALTER TABLE game_versions ADD COLUMN IF NOT EXISTS quarantined boolean NOT NULL DEFAULT false;
ALTER TABLE game_versions ADD COLUMN IF NOT EXISTS metadata jsonb NOT NULL DEFAULT '{}';
ALTER TABLE game_versions ADD COLUMN IF NOT EXISTS released_at timestamptz;
ALTER TABLE games ADD COLUMN IF NOT EXISTS revision integer NOT NULL DEFAULT 0;
-- Quarantining an unrelated private draft invalidates the desk, not the publication snapshot.
ALTER TABLE games ADD COLUMN IF NOT EXISTS moderation_changes integer NOT NULL DEFAULT 0;
ALTER TABLE games ADD COLUMN IF NOT EXISTS visibility text NOT NULL DEFAULT 'public'
    CHECK (visibility IN ('public','link'));
ALTER TABLE games ADD COLUMN IF NOT EXISTS featured_rank smallint CHECK (featured_rank BETWEEN 1 AND 3);
CREATE UNIQUE INDEX IF NOT EXISTS one_featured_slot ON games(featured_rank) WHERE featured_rank IS NOT NULL;
UPDATE game_versions v SET metadata=jsonb_build_object('title',g.title,'description',g.description,
    'controls',g.controls,'tags',g.tags), released_at=CASE WHEN g.published_version_id=v.id THEN g.published_at END
FROM games g WHERE v.game_id=g.id AND v.metadata='{}';

CREATE OR REPLACE VIEW published_games AS
SELECT g.id, g.title, g.author, g.description, g.tags, g.controls, g.published_at,
       v.id AS version, v.prefix, v.files, g.featured_rank
FROM games g JOIN game_versions v
  ON (g.id, g.published_version_id) = (v.game_id, v.id)
WHERE g.status = 'published' AND NOT v.quarantined AND g.visibility='public';

ALTER TABLE games ADD COLUMN IF NOT EXISTS owner_id uuid REFERENCES users(id);
ALTER TABLE games ADD COLUMN IF NOT EXISTS portfolio_linked boolean NOT NULL DEFAULT false;
ALTER TABLE games ADD COLUMN IF NOT EXISTS archived boolean NOT NULL DEFAULT false;
ALTER TABLE games ADD COLUMN IF NOT EXISTS artwork jsonb NOT NULL DEFAULT '{}';
CREATE OR REPLACE VIEW discovery_cards AS
SELECT p.*, g.artwork, g.revision,
   CASE WHEN u.portfolio_enabled AND g.portfolio_linked THEN u.portfolio_id END AS portfolio,
   CASE WHEN u.portfolio_enabled AND g.portfolio_linked THEN u.avatar END AS author_avatar
FROM published_games p JOIN games g ON p.id=g.id
LEFT JOIN users u ON g.owner_id=u.id AND u.role='creator';
CREATE INDEX IF NOT EXISTS versions_sequence ON game_versions(game_id,created_at,id);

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
ALTER TABLE preview_grants ADD COLUMN IF NOT EXISTS opened_at timestamptz;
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
-- Guest support uses a separate private receipt, never an email or an account lookup.
CREATE TABLE IF NOT EXISTS support_tickets (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid REFERENCES users(id) ON DELETE CASCADE,
    receipt_hash bytea UNIQUE NOT NULL CHECK (octet_length(receipt_hash)=32),
    category text NOT NULL CHECK (category IN ('access','credits','publishing','privacy','closure','other')),
    message text NOT NULL CHECK (char_length(message) BETWEEN 4 AND 800),
    created_at timestamptz NOT NULL DEFAULT now(),
    answered_at timestamptz,
    answered_by uuid REFERENCES users(id) ON DELETE SET NULL,
    reply text CHECK (char_length(reply) BETWEEN 2 AND 800),
    CHECK ((answered_at IS NULL)=(reply IS NULL))
);
CREATE INDEX IF NOT EXISTS support_owner ON support_tickets(owner_id,created_at DESC);
CREATE INDEX IF NOT EXISTS support_pending ON support_tickets(created_at) WHERE answered_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS reports_open ON reports(reporter,game_id,version_id) WHERE resolved_at IS NULL;
CREATE TABLE IF NOT EXISTS maintenance_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor uuid NOT NULL, action text NOT NULL, reason text NOT NULL,
    game_id text, version_id text, job_id uuid, new_job_id uuid, report_id uuid,
    created_at timestamptz NOT NULL DEFAULT now()
);

-- Each decision refers to the exact public fields, game revision and immutable package reviewed.
ALTER TABLE maintenance_log ADD COLUMN IF NOT EXISTS target_user_id uuid;
CREATE TABLE IF NOT EXISTS publication_requests (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id uuid NOT NULL REFERENCES users(id),
    request_id uuid NOT NULL,
    job_id uuid NOT NULL REFERENCES generation_jobs(id),
    game_id text NOT NULL,
    version_id text NOT NULL,
    revision integer NOT NULL,
    manifest_sha text NOT NULL,
    cover_sha text NOT NULL,
    snapshot jsonb NOT NULL,
    legacy boolean NOT NULL DEFAULT false,
    status text NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','approved','rejected','cancelled','outdated')),
    created_at timestamptz NOT NULL DEFAULT now(),
    decided_at timestamptz,
    reviewer_id uuid REFERENCES users(id),
    reason text NOT NULL DEFAULT '',
    internal_note text NOT NULL DEFAULT '',
    seen_at timestamptz,
    UNIQUE(owner_id,request_id),
    FOREIGN KEY(game_id,version_id) REFERENCES game_versions(game_id,id),
    CHECK (reviewer_id IS NULL OR reviewer_id<>owner_id),
    CHECK ((status='pending')=(decided_at IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS pending_release ON publication_requests(game_id) WHERE status='pending';
CREATE INDEX IF NOT EXISTS release_history ON publication_requests(game_id,version_id,created_at DESC);
CREATE INDEX IF NOT EXISTS owner_inbox ON publication_requests(owner_id,decided_at DESC);
-- A new installation and a restored pre-policy database both start with manual review.
CREATE TABLE IF NOT EXISTS publication_policy (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    enabled_by uuid REFERENCES users(id) ON DELETE SET NULL,
    revision integer NOT NULL DEFAULT 0 CHECK (revision>=0)
);
INSERT INTO publication_policy DEFAULT VALUES ON CONFLICT DO NOTHING;
ALTER TABLE publication_requests ADD COLUMN IF NOT EXISTS auto_revision integer
    CHECK (auto_revision IS NULL OR
           (auto_revision>0 AND NOT legacy AND status='approved' AND reviewer_id IS NULL));
CREATE TABLE IF NOT EXISTS review_grants (
    grant_hash bytea PRIMARY KEY CHECK (octet_length(grant_hash)=32),
    review_id uuid NOT NULL REFERENCES publication_requests(id) ON DELETE CASCADE,
    session_hash bytea NOT NULL REFERENCES sessions(token_hash) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL,
    opened_at timestamptz
);
CREATE INDEX IF NOT EXISTS review_tokens ON review_grants(review_id,session_hash);
CREATE TABLE IF NOT EXISTS share_links (
    game_id text PRIMARY KEY REFERENCES games(id),
    link_hash bytea NOT NULL UNIQUE CHECK (octet_length(link_hash)=32),
    created_at timestamptz NOT NULL DEFAULT now()
);
-- The old creator workflow also copied the implicit email prefix into games.author.
-- Scrub that legacy default once without rewriting independently approved public profiles.
UPDATE games g SET author=u.display_name FROM users u
 WHERE g.owner_id=u.id AND NOT u.nickname_confirmed
   AND g.author=left(split_part(u.email,'@',1),24)
   AND NOT EXISTS (SELECT 1 FROM publication_requests r WHERE r.game_id=g.id AND r.status='approved');
-- Keep an existing live game available during migration. Flag it for an actual human review.
INSERT INTO publication_requests(owner_id,request_id,job_id,game_id,version_id,revision,
        manifest_sha,cover_sha,snapshot,legacy)
SELECT g.owner_id,gen_random_uuid(),j.id,g.id,v.id,g.revision,
    v.files->'manifest.json'->>'sha256',v.files->'cover.png'->>'sha256',
    jsonb_build_object('title',g.title,'author',u.display_name,'description',g.description,'tag',g.tags[1],
                       'controls',g.controls,'visibility',g.visibility),true
FROM games g JOIN game_versions v ON (g.id,g.published_version_id)=(v.game_id,v.id)
JOIN users u ON u.id=g.owner_id
JOIN LATERAL (SELECT id FROM generation_jobs j WHERE j.owner_id=g.owner_id AND j.game_id=g.id
      AND j.version_id=v.id AND j.status='succeeded' ORDER BY j.completed_at DESC LIMIT 1) j ON true
WHERE g.owner_id IS NOT NULL AND g.status='published' AND NOT v.quarantined
 AND v.files ?& array['manifest.json','cover.png']
 AND NOT EXISTS (SELECT 1 FROM publication_requests r WHERE r.game_id=g.id)
ON CONFLICT DO NOTHING;

-- Existing installations opt in to daily caps explicitly. NULL is unconfigured, 0 is closed.
CREATE TABLE IF NOT EXISTS generation_policy (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    default_daily integer CHECK (default_daily BETWEEN 0 AND 10000),
    model_limit integer CHECK (model_limit BETWEEN 0 AND 1000000),
    paused boolean NOT NULL DEFAULT false,
    revision integer NOT NULL DEFAULT 0,
    azure_usd numeric(10,2) CHECK (azure_usd >= 0),
    azure_expiry date,
    azure_checked_at timestamptz
);
INSERT INTO generation_policy DEFAULT VALUES ON CONFLICT DO NOTHING;
ALTER TABLE users ADD COLUMN IF NOT EXISTS daily_limit integer CHECK (daily_limit BETWEEN 0 AND 10000);
ALTER TABLE users ADD COLUMN IF NOT EXISTS generation_paused boolean NOT NULL DEFAULT false;
ALTER TABLE users ADD COLUMN IF NOT EXISTS limit_revision integer NOT NULL DEFAULT 0;
ALTER TABLE generation_jobs ADD COLUMN IF NOT EXISTS billing_mode text NOT NULL DEFAULT 'standard'
    CHECK(billing_mode IN ('standard','support','upload'));
CREATE OR REPLACE FUNCTION quota_day() RETURNS date LANGUAGE SQL STABLE AS
    $$ SELECT (now() AT TIME ZONE 'Asia/Shanghai')::date $$;

CREATE TABLE IF NOT EXISTS quota_changes (
    request_id uuid PRIMARY KEY,
    actor uuid NOT NULL,
    owner_id uuid REFERENCES users(id) ON DELETE CASCADE,
    day date NOT NULL DEFAULT quota_day(),
    created_at timestamptz NOT NULL DEFAULT now(),
    delta integer NOT NULL DEFAULT 0 CHECK(delta BETWEEN -10000 AND 10000),
    reason text NOT NULL,
    payload jsonb NOT NULL,
    previous jsonb NOT NULL,
    updated jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS quota_overrides ON quota_changes(owner_id,day);

-- A job can have exactly one hold and at most one terminal movement. Past jobs are not billed.
CREATE TABLE IF NOT EXISTS task_credits (
    job_id uuid PRIMARY KEY REFERENCES generation_jobs(id) ON DELETE CASCADE,
    owner_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    day date NOT NULL DEFAULT quota_day(),
    reserved_at timestamptz NOT NULL DEFAULT now(),
    state text NOT NULL CHECK(state IN ('held','spent','released','exempt')),
    settled_at timestamptz,
    CHECK((state IN ('spent','released')) = (settled_at IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS daily_credits ON task_credits(owner_id,day);
CREATE OR REPLACE FUNCTION settle_credit() RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.status IS DISTINCT FROM OLD.status AND NEW.status IN ('succeeded','failed','cancelled') THEN
        UPDATE task_credits SET state=CASE WHEN NEW.status='succeeded' THEN 'spent' ELSE 'released' END,
            settled_at=clock_timestamp() WHERE job_id=NEW.id AND state='held';
    END IF;
    RETURN NEW;
END $$;
DROP TRIGGER IF EXISTS credit_settlement ON generation_jobs;
CREATE TRIGGER credit_settlement AFTER UPDATE OF status ON generation_jobs
    FOR EACH ROW EXECUTE FUNCTION settle_credit();

CREATE TABLE IF NOT EXISTS model_usage (
    job_id uuid NOT NULL REFERENCES generation_jobs(id) ON DELETE CASCADE,
    ordinal integer NOT NULL CHECK (ordinal > 0),
    day date NOT NULL DEFAULT quota_day(),
    reserved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at timestamptz,
    node text,
    ok boolean,
    http_status integer,
    elapsed_ms integer,
    input_tokens bigint, output_tokens bigint, total_tokens bigint,
    PRIMARY KEY (job_id,ordinal)
);
CREATE INDEX IF NOT EXISTS model_usage_day ON model_usage(day);
CREATE OR REPLACE VIEW account_balance AS
WITH debits AS (
    SELECT owner_id,count(*) FILTER(WHERE state='spent')::int AS spent,
        count(*) FILTER(WHERE state='held')::int AS held
    FROM task_credits WHERE day=quota_day() GROUP BY owner_id
), extra AS (
    SELECT owner_id,sum(delta)::int AS delta FROM quota_changes
    WHERE day=quota_day() AND owner_id IS NOT NULL GROUP BY owner_id
)
SELECT u.id,u.role,u.display_name,u.daily_limit,u.generation_paused AS paused,u.limit_revision AS revision,
    coalesce(u.daily_limit,p.default_daily) AS allocation,coalesce(x.delta,0) AS adjustment,
    coalesce(d.held,0) AS held,coalesce(d.spent,0) AS spent,
    CASE WHEN coalesce(u.daily_limit,p.default_daily) IS NOT NULL THEN
    greatest(0,coalesce(u.daily_limit,p.default_daily)+coalesce(x.delta,0)-coalesce(d.held,0)-coalesce(d.spent,0)) END AS remaining
FROM users u CROSS JOIN generation_policy p LEFT JOIN debits d ON u.id=d.owner_id
    LEFT JOIN extra x ON u.id=x.owner_id;

-- The long-lived token is kept in a URL fragment. Only its digest reaches storage.
ALTER TABLE share_links ADD COLUMN IF NOT EXISTS id uuid NOT NULL DEFAULT gen_random_uuid();
CREATE UNIQUE INDEX IF NOT EXISTS share_link_identity ON share_links(id);
CREATE TABLE IF NOT EXISTS share_visits (
    grant_hash bytea PRIMARY KEY CHECK (octet_length(grant_hash)=32),
    link_id uuid NOT NULL REFERENCES share_links(id) ON DELETE CASCADE,
    version_id text NOT NULL,
    expires_at timestamptz NOT NULL DEFAULT now()+interval '1 hour'
);
CREATE INDEX IF NOT EXISTS visit_expiry ON share_visits(expires_at);
CREATE INDEX IF NOT EXISTS visit_link ON share_visits(link_id);
CREATE OR REPLACE VIEW released_versions AS
    SELECT g.id,g.title,g.author,g.description,g.tags,g.controls,g.published_at,g.visibility,
         v.id AS version,v.prefix,v.files,g.owner_id,g.featured_rank
    FROM games g JOIN game_versions v ON (v.game_id,v.id)=(g.id,g.published_version_id)
    WHERE g.status='published' AND NOT v.quarantined;
CREATE OR REPLACE VIEW active_link_visits AS
    SELECT t.grant_hash,r.id,r.version,r.prefix,r.files
    FROM share_visits t JOIN share_links l ON t.link_id=l.id
    JOIN released_versions r ON r.id=l.game_id AND r.version=t.version_id
    WHERE t.expires_at>now() AND r.visibility='link';

-- Anonymous tab sessions. No IP, account, free text, full URL or game input is stored.
CREATE TABLE IF NOT EXISTS play_sessions (
    game_id text NOT NULL,
    version_id text NOT NULL,
    session_hash bytea NOT NULL CHECK(octet_length(session_hash)=32),
    created_at timestamptz NOT NULL DEFAULT now(),
    device text NOT NULL CHECK(device IN ('touch','desktop')),
    source text NOT NULL CHECK(source IN ('discover','next','recent','link','direct')),
    loaded boolean NOT NULL DEFAULT false,
    ready boolean NOT NULL DEFAULT false,
    started boolean NOT NULL DEFAULT false,
    completed boolean NOT NULL DEFAULT false,
    replayed boolean NOT NULL DEFAULT false,
    continued boolean NOT NULL DEFAULT false,
    failed boolean NOT NULL DEFAULT false,
    feedback text CHECK(feedback IN ('fun','unclear','hard','stuck')),
    PRIMARY KEY(game_id,version_id,session_hash),
    FOREIGN KEY(game_id,version_id) REFERENCES game_versions(game_id,id) ON DELETE CASCADE,
    CHECK(NOT ready OR loaded),
    CHECK(ready OR NOT (started OR completed OR replayed)),
    CHECK(NOT continued OR completed)
);
CREATE INDEX IF NOT EXISTS play_rate ON play_sessions(created_at);
CREATE INDEX IF NOT EXISTS play_versions_recent ON play_sessions(game_id,version_id,created_at);
CREATE TABLE IF NOT EXISTS catalog_settings (
    singleton boolean PRIMARY KEY DEFAULT true CHECK(singleton),
    revision integer NOT NULL DEFAULT 0
);

-- Ephemeral worker liveness and transport mode. Never share endpoints, credentials or host names.
CREATE TABLE IF NOT EXISTS worker_status (
    worker_id uuid PRIMARY KEY,
    transport text NOT NULL CHECK(transport IN ('https','demo_http','unconfigured','blocked')),
    checked_at timestamptz NOT NULL DEFAULT now()
);
