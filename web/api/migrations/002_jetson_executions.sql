CREATE TABLE IF NOT EXISTS prebot_executions (
  run_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  order_uid UUID NOT NULL REFERENCES prebot_orders(order_uid),
  attempt_no INTEGER NOT NULL CHECK (attempt_no > 0),
  device_id TEXT NOT NULL CHECK (length(device_id) BETWEEN 1 AND 100),
  claim_request_id UUID NOT NULL,
  execution_mode TEXT NOT NULL DEFAULT 'transport_test' CHECK (execution_mode IN ('transport_test', 'robot')),
  state TEXT NOT NULL DEFAULT 'claimed' CHECK (state IN ('claimed', 'received', 'running', 'completed', 'failed', 'needs_review')),
  claimed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  completed_at TIMESTAMPTZ,
  UNIQUE (order_uid, attempt_no),
  UNIQUE (device_id, claim_request_id)
);

CREATE INDEX IF NOT EXISTS prebot_executions_device_active_idx
  ON prebot_executions (device_id, state, claimed_at DESC);

CREATE INDEX IF NOT EXISTS prebot_executions_order_claimed_idx
  ON prebot_executions (order_uid, claimed_at DESC);

CREATE TABLE IF NOT EXISTS prebot_execution_events (
  event_id UUID PRIMARY KEY,
  run_id UUID NOT NULL REFERENCES prebot_executions(run_id),
  device_id TEXT NOT NULL,
  event_type TEXT NOT NULL CHECK (event_type IN ('received', 'started', 'completed', 'failed')),
  reported_at TIMESTAMPTZ NOT NULL,
  received_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  payload JSONB NOT NULL DEFAULT '{}'::jsonb,
  CHECK (jsonb_typeof(payload) = 'object')
);

CREATE INDEX IF NOT EXISTS prebot_execution_events_run_received_idx
  ON prebot_execution_events (run_id, received_at);
