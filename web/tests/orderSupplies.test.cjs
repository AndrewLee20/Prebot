const { test } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { buildSync } = require('esbuild');

// TypeScript 주문 로직을 esbuild로 묶어 Node 테스트에서 실행한다.
const bundle = buildSync({
  stdin: {
    contents: `export * from './services/orderService'; export * from './data/menu';`,
    resolveDir: path.resolve(__dirname, '../src'),
    loader: 'ts',
  },
  bundle: true,
  platform: 'node',
  format: 'cjs',
  write: false,
});
const compiled = { exports: {} };
new Function('module', 'exports', bundle.outputFiles[0].text)(compiled, compiled.exports);
const { createOrderPayload, printOrderJson, menuItems } = compiled.exports;

function line(id, size, quantity = 1, temperature = 'ICE', dineType = 'FOR_HERE') {
  const item = menuItems.find((menu) => menu.id === id);
  size ??= item?.sizes[0];
  return { menuId: id, item, size, quantity, temperature, dineType, key: `${id}:${size}:${temperature}` };
}
function payload(items) {
  return createOrderPayload({
    id: 'order-test', orderNumber: 7, status: 'RECEIVED', items,
    totalPrice: 10000, createdAt: '2026-10-21T06:30:25.000Z',
  });
}
const supply = (item, quantity, size) => ({ item, ...(size ? { size } : {}), quantity });

test('ICE Tall 음료 1개: 컵/뚜껑 Tall, 빨대와 물티슈 포함', () => {
  assert.deepEqual(payload([line('americano')]).supplies, [
    supply('cup', 1, 'Tall'), supply('lid', 1, 'Tall'), supply('straw', 1), supply('wet_tissue', 1),
  ]);
});
test('에스프레소는 items BASIC을 유지하고 cup만 S, lid는 BASIC, straw 없음', () => {
  const result = payload([line('espresso', 'BASIC', 1, 'HOT')]);
  assert.deepEqual(result.items, [{ menu: 'Espresso', temperature: 'HOT', size: 'BASIC', quantity: 1 }]);
  assert.deepEqual(result.supplies, [
    supply('cup', 1, 'S'), supply('lid', 1, 'BASIC'), supply('wet_tissue', 1),
  ]);
});
test('HOT Tall 및 Venti 음료에는 빨대 없이 기존 크기의 컵/뚜껑과 물티슈', () => {
  assert.deepEqual(payload([line('americano', 'Tall', 1, 'HOT')]).supplies, [
    supply('cup', 1, 'Tall'), supply('lid', 1, 'Tall'), supply('wet_tissue', 1),
  ]);
  assert.deepEqual(payload([line('americano', 'Venti', 1, 'HOT')]).supplies, [
    supply('cup', 1, 'Venti'), supply('lid', 1, 'Venti'), supply('wet_tissue', 1),
  ]);
});
test('ICE Venti 음료는 Venti 컵/뚜껑과 음료 수량만큼 빨대', () => {
  assert.deepEqual(payload([line('americano', 'Venti', 3, 'ICE')]).supplies, [
    supply('cup', 3, 'Venti'), supply('lid', 3, 'Venti'), supply('straw', 3), supply('wet_tissue', 3),
  ]);
});
test('에스프레소 1 + HOT Tall 2 + ICE Tall 3: 컵은 S 1/Tall 5, 빨대 3', () => {
  assert.deepEqual(payload([
    line('espresso', 'BASIC', 1, 'HOT'),
    line('americano', 'Tall', 2, 'HOT'),
    line('americano', 'Tall', 3, 'ICE'),
  ]).supplies, [
    supply('cup', 1, 'S'), supply('lid', 1, 'BASIC'), supply('wet_tissue', 6),
    supply('cup', 5, 'Tall'), supply('lid', 5, 'Tall'), supply('straw', 3),
  ]);
});
test('디저트 단독에는 컵/빨대 없이 포크와 물티슈, 혼합 주문은 기존 규칙대로 합산', () => {
  assert.deepEqual(payload([line('chocolate-cake', 'S')]).supplies, [
    supply('fork', 1), supply('wet_tissue', 1),
  ]);
  assert.deepEqual(payload([line('americano'), line('cheesecake', 'S', 2)]).supplies, [
    supply('cup', 1, 'Tall'), supply('lid', 1, 'Tall'), supply('straw', 1), supply('wet_tissue', 3),
    supply('fork', 2),
  ]);
});
test('모든 기존 메뉴에 물품 규칙 적용, 매장/포장 규칙 동일', () => {
  for (const item of menuItems) {
    const selection = line(item.id, item.sizes[0], 1, item.temperatures[0]);
    const here = payload([selection]);
    const takeout = payload([{ ...selection, dineType: 'TO_GO' }]);
    assert.equal(here.orderType, 'for_here');
    assert.equal(takeout.orderType, 'takeout');
    assert.deepEqual(here.supplies, takeout.supplies);
  }
});
test('기존 주문번호/메뉴/옵션 유지, 입력 불변, JSON 문자열 출력 한 번', () => {
  const items = [line('americano', 'Venti', 2)];
  const before = JSON.stringify(items);
  const result = payload(items);
  assert.equal(result.orderId, 7);
  assert.deepEqual(result.items, [{ menu: 'Americano', temperature: 'ICE', size: 'Venti', quantity: 2 }]);
  assert.equal(JSON.stringify(items), before);
  const messages = [];
  const original = console.log;
  try {
    console.log = (message) => messages.push(message);
    printOrderJson(result);
  } finally { console.log = original; }
  assert.equal(messages.length, 1);
  assert.ok(messages[0].includes(JSON.stringify(result, null, 2)));
});
test('빈 주문, 혼합 주문, 잘못된 수량은 JSON 생성 전 차단', () => {
  assert.throws(() => payload([]));
  assert.throws(() => payload([line('americano'), line('cafe-latte', 'Tall', 1, 'HOT', 'TO_GO')]));
  assert.throws(() => payload([line('americano', 'Venti', 0)]));
});
