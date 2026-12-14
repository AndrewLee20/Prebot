/** 방금 담은 수량만 빼고, 남는 수량이 없으면 항목을 제거한다. */
export function removeAddedQuantity<T extends { key: string; quantity: number }>(lines: T[], key: string, quantity: number): T[] {
  return lines.flatMap((line) => {
    if (line.key !== key) return [line];
    return line.quantity > quantity ? [{ ...line, quantity: line.quantity - quantity }] : [];
  });
}
