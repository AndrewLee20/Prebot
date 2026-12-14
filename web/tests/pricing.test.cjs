const { test } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { buildSync } = require('esbuild');

const load = (file) => {
  const bundle = buildSync({
    entryPoints: [path.resolve(__dirname, file)], bundle: true, platform: 'node', format: 'cjs', write: false,
  });
  const compiled = { exports: {} };
  new Function('module', 'exports', bundle.outputFiles[0].text)(compiled, compiled.exports);
  return compiled.exports;
};
const { unitPrice, linePrice, cartPrice } = load('../src/services/pricing.ts');
const { menuItems } = load('../src/data/menu.ts');
const menu = (id) => menuItems.find((item) => item.id === id);
const line = (id, size, quantity) => ({ item: menu(id), size, quantity });

test('Venti는 기본 가격에 1,000원이 더해진다', () => {
  assert.equal(unitPrice(menu('cafe-latte'), 'Tall'), 4500);
  assert.equal(unitPrice(menu('cafe-latte'), 'Venti'), 5500);
});

test('항목 금액은 Venti 추가금까지 수량만큼 곱한다', () => {
  assert.equal(linePrice(line('cafe-latte', 'Venti', 3)), 16500);
});

test('장바구니 합계는 사이즈별 금액을 더한다', () => {
  assert.equal(cartPrice([line('cafe-latte', 'Venti', 2), line('americano', 'Tall', 1)]), 15000);
  assert.equal(cartPrice([]), 0);
});
