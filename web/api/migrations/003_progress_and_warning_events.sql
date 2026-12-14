ALTER TABLE prebot_execution_events
  DROP CONSTRAINT IF EXISTS prebot_execution_events_event_type_check;

ALTER TABLE prebot_execution_events
  ADD CONSTRAINT prebot_execution_events_event_type_check
  CHECK (event_type IN ('received', 'started', 'progress', 'warning', 'completed', 'failed'));

COMMENT ON COLUMN prebot_execution_events.payload IS
  'progress: step_id, step_label, state, progress, warning: code, message, severity, blocking';
