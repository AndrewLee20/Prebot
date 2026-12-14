import type { CartLine } from '../types/cart';
import type { MenuSize, Temperature } from '../types/menu';
import type { Order } from '../types/order';
import { calculateSupplies, type Supply } from './supplyRules';

/** Existing fields stay compatible; orderUid identifies an order across dates/kiosks. */
export interface OrderPayload {
  schemaVersion: 1;
  orderUid: string;
  orderId: number;
  orderDate: string;
  orderTime: string;
  orderType: 'for_here' | 'takeout';
  supplies: Supply[];
  items: {
    menu: string;
    temperature: Temperature;
    size: MenuSize;
    quantity: number;
  }[];
}

/** 주문 파일 기능과 무관하게 주문 시스템 전반에서 사용하는 고유 ID 생성기. */
export function createOrderUid(): string {
  if (typeof crypto === 'undefined') throw new Error('주문 ID 생성 기능을 사용할 수 없습니다.');
  if (typeof crypto.randomUUID === 'function') return crypto.randomUUID();
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = [...bytes].map((byte) => byte.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

/** 주문번호 발급 및 저장 전에 검사한다. */
export function validateOrderItems(items: CartLine[]): void {
  if (!Array.isArray(items) || items.length === 0) {
    throw new Error('주문할 메뉴가 없습니다.');
  }
  const dineType = items[0]?.dineType;
  if (dineType !== 'FOR_HERE' && dineType !== 'TO_GO') {
    throw new Error('유효하지 않은 주문 방식입니다.');
  }
  for (const line of items) {
    if (!line || line.dineType !== dineType) {
      throw new Error('매장 이용과 To Go는 함께 주문할 수 없습니다.');
    }
    if (typeof line.item?.nameEn !== 'string' || !line.item.nameEn.trim()) {
      throw new Error('메뉴 영어 이름이 필요합니다.');
    }
    if (!['ICE', 'HOT'].includes(line.temperature)
      || !['S', 'BASIC', 'Tall', 'Venti'].includes(line.size)
      || !line.item.temperatures.includes(line.temperature)
      || !line.item.sizes.includes(line.size)) {
      throw new Error('유효하지 않은 메뉴 옵션입니다.');
    }
    if (!Number.isSafeInteger(line.quantity) || line.quantity < 1) {
      throw new Error('주문 수량은 1 이상의 정수여야 합니다.');
    }
  }
}

/** 확정된 주문의 번호와 생성 시각을 재사용하며 저장소를 변경하지 않는다. */
export function createOrderPayload(order: Order): OrderPayload {
  validateOrderItems(order.items);
  if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$/.test(order.id)) {
    throw new Error('유효하지 않은 주문 고유 ID입니다.');
  }
  if (!Number.isSafeInteger(order.orderNumber) || order.orderNumber < 1) {
    throw new Error('유효하지 않은 주문번호입니다.');
  }
  const date = new Date(order.createdAt);
  if (Number.isNaN(date.getTime())) throw new Error('유효하지 않은 주문 시각입니다.');
  const pad = (value: number) => String(value).padStart(2, '0');

  return {
    schemaVersion: 1,
    orderUid: order.id,
    orderId: order.orderNumber,
    orderDate: `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`,
    orderTime: `${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`,
    orderType: order.items[0].dineType === 'TO_GO' ? 'takeout' : 'for_here',
    supplies: calculateSupplies(order.items),
    items: order.items.map((line) => ({
      menu: line.item.nameEn,
      temperature: line.temperature,
      size: line.size,
      quantity: line.quantity,
    })),
  };
}

export function printOrderJson(payload: OrderPayload): void {
  console.log(`========== PREBOT ORDER JSON ==========\n\n${JSON.stringify(payload, null, 2)}\n\n=======================================`);
}
