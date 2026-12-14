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
