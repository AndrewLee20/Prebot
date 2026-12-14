import type { OrderPayload } from './orderService';

/** Sends the exact order payload used by the console output to the configured backend. */
export async function sendOrderJson(payload: OrderPayload): Promise<{ orderId: number }> {
  const endpoint = import.meta.env.VITE_ORDERS_API_URL?.trim() || '/api/v1/orders';

  const response = await fetch(endpoint, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Idempotency-Key': payload.orderUid,
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const detail = (await response.text()).trim();
    throw new Error(`주문 API 오류 (${response.status})${detail ? `: ${detail.slice(0, 300)}` : ''}`);
  }
  const receipt = await response.json() as { orderId: number };
  if (!Number.isSafeInteger(receipt.orderId) || receipt.orderId < 1) throw new Error('서버 주문번호가 올바르지 않습니다.');
  return receipt;
}
