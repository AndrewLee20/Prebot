CREATE TABLE IF NOT EXISTS prebot_orders (
  order_uid UUID PRIMARY KEY,
  order_id BIGINT NOT NULL CHECK (order_id > 0),
  order_date DATE NOT NULL,
  order_time TIME NOT NULL,
  order_type TEXT NOT NULL CHECK (order_type IN ('for_here', 'takeout')),
  status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'claimed', 'received', 'running', 'completed', 'failed', 'needs_review')),
  payload JSONB NOT NULL,
  received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  CHECK (payload->>'schemaVersion' = '1'),
  CHECK (payload->>'orderUid' = order_uid::text)
);

CREATE INDEX IF NOT EXISTS prebot_orders_status_received_idx
  ON prebot_orders (status, received_at);
