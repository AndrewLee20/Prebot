-- Run only against a freshly migrated disposable PostgreSQL database.
BEGIN;
DO $$
DECLARE
  first_uid UUID := '00000000-0000-4000-8000-000000000101';
  second_uid UUID := '00000000-0000-4000-8000-000000000102';
  third_uid UUID := '00000000-0000-4000-8000-000000000103';
  selected_uid UUID;
  version_before BIGINT;
BEGIN
  INSERT INTO prebot_orders (order_uid, order_id, order_date, order_time, order_type, payload, received_at, queue_position)
  VALUES
    (first_uid, 9101, CURRENT_DATE, LOCALTIME, 'takeout', jsonb_build_object('schemaVersion',1,'orderUid',first_uid::text), '2026-12-04 10:00:00+09', 1),
    (second_uid, 9102, CURRENT_DATE, LOCALTIME, 'takeout', jsonb_build_object('schemaVersion',1,'orderUid',second_uid::text), '2026-12-04 10:00:00+09', 2),
    (third_uid, 9103, CURRENT_DATE, LOCALTIME, 'takeout', jsonb_build_object('schemaVersion',1,'orderUid',third_uid::text), '2026-12-04 10:01:00+09', 3);

  SELECT order_uid INTO selected_uid FROM prebot_orders WHERE status = 'queued'
  ORDER BY queue_position, received_at, order_uid LIMIT 1;
  IF selected_uid <> first_uid THEN RAISE EXCEPTION 'FIFO claim order mismatch'; END IF;

  -- Manager reorders queued orders; a subsequent claim uses that exact order.
  UPDATE prebot_orders SET queue_position = CASE order_uid WHEN third_uid THEN 1 WHEN second_uid THEN 2 ELSE 3 END
  WHERE order_uid IN (first_uid, second_uid, third_uid);
  SELECT order_uid INTO selected_uid FROM prebot_orders WHERE status = 'queued'
  ORDER BY queue_position, received_at, order_uid LIMIT 1;
  IF selected_uid <> third_uid THEN RAISE EXCEPTION 'manual queue order was not used by claim'; END IF;

  INSERT INTO prebot_executions (order_uid, attempt_no, device_id, claim_request_id, execution_mode, state)
  VALUES (selected_uid, 1, 'test-device', '00000000-0000-4000-8000-000000000201', 'simulation', 'claimed');
  INSERT INTO prebot_executions (order_uid, attempt_no, device_id, claim_request_id, execution_mode, state)
  VALUES (second_uid, 1, 'test-device', '00000000-0000-4000-8000-000000000201', 'simulation', 'claimed')
  ON CONFLICT (device_id, claim_request_id) DO NOTHING;
  IF (SELECT COUNT(*) FROM prebot_executions WHERE device_id = 'test-device' AND claim_request_id = '00000000-0000-4000-8000-000000000201') <> 1 THEN
    RAISE EXCEPTION 'duplicate claim request created more than one run';
  END IF;
  INSERT INTO prebot_execution_events (event_id, run_id, device_id, event_type, reported_at, payload)
  SELECT '00000000-0000-4000-8000-000000000202', run_id, 'test-device', 'received', NOW(), '{"message":"received"}'::jsonb
  FROM prebot_executions WHERE device_id = 'test-device' AND claim_request_id = '00000000-0000-4000-8000-000000000201';
  INSERT INTO prebot_execution_events (event_id, run_id, device_id, event_type, reported_at, payload)
  SELECT '00000000-0000-4000-8000-000000000202', run_id, 'test-device', 'received', NOW(), '{"message":"received"}'::jsonb
  FROM prebot_executions WHERE device_id = 'test-device' AND claim_request_id = '00000000-0000-4000-8000-000000000201'
  ON CONFLICT (event_id) DO NOTHING;
  IF (SELECT COUNT(*) FROM prebot_execution_events WHERE event_id = '00000000-0000-4000-8000-000000000202') <> 1 THEN
    RAISE EXCEPTION 'duplicate event ID created a second event';
  END IF;

  UPDATE prebot_orders SET status = 'claimed', queue_position = NULL WHERE order_uid = selected_uid;
  SELECT COALESCE(MAX(queue_position), 0) + 1 INTO version_before FROM prebot_orders WHERE status = 'queued';
  INSERT INTO prebot_orders (order_uid, order_id, order_date, order_time, order_type, payload, queue_position)
  VALUES ('00000000-0000-4000-8000-000000000104', 9104, CURRENT_DATE, LOCALTIME, 'takeout',
    jsonb_build_object('schemaVersion',1,'orderUid','00000000-0000-4000-8000-000000000104'), version_before);
  IF (SELECT queue_position FROM prebot_orders WHERE order_id = 9104) <> version_before THEN
    RAISE EXCEPTION 'new order was not appended to queue tail';
  END IF;

  UPDATE prebot_orders orders SET queue_position = fifo.position
  FROM (SELECT order_uid, ROW_NUMBER() OVER (ORDER BY received_at, order_uid) AS position
        FROM prebot_orders WHERE status = 'queued') fifo
  WHERE orders.order_uid = fifo.order_uid;
  IF (SELECT order_uid FROM prebot_orders WHERE status = 'queued' ORDER BY queue_position LIMIT 1) <> first_uid THEN
    RAISE EXCEPTION 'FIFO restore failed';
  END IF;

  SELECT version INTO version_before FROM prebot_queue_state WHERE id = TRUE;
  UPDATE prebot_queue_state SET version = version + 1 WHERE id = TRUE;
  IF version_before = (SELECT version FROM prebot_queue_state WHERE id = TRUE) THEN
    RAISE EXCEPTION 'stale expected queue version was not detected';
  END IF;
END $$;
ROLLBACK;
