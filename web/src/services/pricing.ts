import type { MenuItem, MenuSize } from '../types/menu';

const VENTI_SURCHARGE = 1000;

/** 화면에 보이는 모든 금액(옵션 창·장바구니·주문내역)은 여기서 계산한다. */
export function unitPrice(item: MenuItem, size: MenuSize): number {
  return item.price + (item.sizes.length > 1 && size === 'Venti' ? VENTI_SURCHARGE : 0);
}

type PricedLine = { item: MenuItem; size: MenuSize; quantity: number };

export function linePrice(line: PricedLine): number {
  return unitPrice(line.item, line.size) * line.quantity;
}

export function cartPrice(lines: PricedLine[]): number {
  return lines.reduce((sum, line) => sum + linePrice(line), 0);
}
