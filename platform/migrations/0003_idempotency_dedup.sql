-- A logical request may only be submitted once, even if a retry supplies a new key.
CREATE UNIQUE INDEX IF NOT EXISTS idempotency_request_unique
    ON idempotency_keys (scope, request_sha256);

-- The request identifier is also unique across run records. Null fixture requests remain unrestricted.
CREATE UNIQUE INDEX IF NOT EXISTS runs_request_id_unique
    ON runs (request_id) WHERE request_id IS NOT NULL;
