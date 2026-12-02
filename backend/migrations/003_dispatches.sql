CREATE TABLE garment_grades (
    garment_id text PRIMARY KEY,
    grade text NOT NULL CHECK (grade IN ('ready','spot','stitch','rebuild')),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE garment_withdrawals (
    garment_id text PRIMARY KEY,
    created_by uuid NOT NULL REFERENCES users(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE dispatches (
    id uuid PRIMARY KEY,
    seq bigint GENERATED ALWAYS AS IDENTITY,
    created_by uuid NOT NULL REFERENCES users(id),
    request_key text,
    sample_hash char(64) NOT NULL,
    state text NOT NULL CHECK (state IN ('published','stopped')),
    items jsonb,
    intervals jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (created_by, request_key),
    CHECK ((state='published') = (items IS NOT NULL AND intervals IS NOT NULL))
);
CREATE INDEX dispatches_recent ON dispatches (seq DESC);
