export function isHorizontalSwipe(dx: number, dy: number) {
  return Math.abs(dx) > 10 && Math.abs(dx) > Math.abs(dy) * 1.3;
}

export function adjacentPage(index: number, dx: number, pageCount: number) {
  if (dx === 0) return index;
  const next = index + (dx < 0 ? 1 : -1);
  return next >= 0 && next < pageCount ? next : index;
}

export function shouldCompleteSwipe(dx: number, width: number, elapsedMs: number) {
  const distance = Math.abs(dx);
  return distance >= Math.min(90, width * 0.22)
    || (distance >= 30 && distance / Math.max(1, elapsedMs) >= 0.45);
}
