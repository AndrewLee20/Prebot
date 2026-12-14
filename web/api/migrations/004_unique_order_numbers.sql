CREATE SEQUENCE IF NOT EXISTS prebot_order_number_seq;

WITH numbered AS (
  SELECT order_uid, ROW_NUMBER() OVER (ORDER BY received_at, order_uid) AS new_number
  FROM prebot_orders
)
UPDATE prebot_orders AS orders
SET order_id = numbered.new_number,
    payload = jsonb_set(orders.payload, '{orderId}', to_jsonb(numbered.new_number), true)
FROM numbered
WHERE orders.order_uid = numbered.order_uid;

SELECT setval('prebot_order_number_seq', GREATEST((SELECT COALESCE(MAX(order_id), 0) FROM prebot_orders), 1), true);

CREATE UNIQUE INDEX IF NOT EXISTS prebot_orders_order_id_unique_idx ON prebot_orders (order_id);
