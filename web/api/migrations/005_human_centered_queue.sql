-- A single serialized queue is shared by the admin board and device claim API.
CREATE TABLE IF NOT EXISTS prebot_queue_state (
  id BOOLEAN PRIMARY KEY DEFAULT TRUE CHECK (id),
  version BIGINT NOT NULL DEFAULT 1 CHECK (version > 0),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_by TEXT NOT NULL DEFAULT 'migration'
);

INSERT INTO prebot_queue_state (id) VALUES (TRUE)
ON CONFLICT (id) DO NOTHING;

ALTER TABLE prebot_orders ADD COLUMN IF NOT EXISTS queue_position BIGINT;

WITH numbered AS (
  SELECT order_uid,
    COALESCE((SELECT MAX(queue_position) FROM prebot_orders WHERE status = 'queued'), 0)
      + ROW_NUMBER() OVER (ORDER BY received_at, order_uid) AS position
  FROM prebot_orders
  WHERE status = 'queued' AND queue_position IS NULL
)
UPDATE prebot_orders AS orders
SET queue_position = numbered.position
FROM numbered
WHERE orders.order_uid = numbered.order_uid AND orders.queue_position IS NULL;

UPDATE prebot_orders SET queue_position = NULL WHERE status <> 'queued';
CREATE INDEX IF NOT EXISTS prebot_orders_queue_position_idx
  ON prebot_orders (queue_position, received_at, order_uid)
  WHERE status = 'queued';

CREATE TABLE IF NOT EXISTS prebot_queue_audit (
  audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  queue_version BIGINT NOT NULL,
  action TEXT NOT NULL CHECK (action IN ('order_added', 'claimed', 'reorder', 'fifo_restore', 'reactivate')),
  changed_by TEXT NOT NULL,
  changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  before_order_uids UUID[] NOT NULL,
  after_order_uids UUID[] NOT NULL
);

ALTER TABLE prebot_executions
  DROP CONSTRAINT IF EXISTS prebot_executions_execution_mode_check;
ALTER TABLE prebot_executions
  ADD CONSTRAINT prebot_executions_execution_mode_check
  CHECK (execution_mode IN ('transport_test', 'simulation', 'robot'));

COMMENT ON TABLE prebot_queue_state IS
  'Queue version is a transaction lock and optimistic concurrency token shared by admin reorder, order intake, and device claims.';
COMMENT ON TABLE prebot_queue_audit IS
  'Audit trail for queue order changes, including before/after order UID arrays.';
COMMENT ON COLUMN prebot_orders.queue_position IS
  'Explicit FIFO/manual position for queued orders, null after claim or hold.';
