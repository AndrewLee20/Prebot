const { test } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { buildSync } = require('esbuild');

const bundle = buildSync({
  entryPoints: [path.resolve(__dirname, '../src/services/cartUndo.ts')],
  bundle: true,
  platform: 'node',
  format: 'cjs',
  write: false,
});
const compiled = { exports: {} };
new Function('module', 'exports', bundle.outputFiles[0].text)(compiled, compiled.exports);
const { removeAddedQuantity } = compiled.exports;

test('방금 새로 담은 항목을 되돌리면 장바구니에서 빠진다', () => {
  const lines = [{ key: 'a', quantity: 1 }, { key: 'b', quantity: 2 }];
  assert.deepEqual(removeAddedQuantity(lines, 'b', 2), [{ key: 'a', quantity: 1 }]);
});

test('이미 있던 항목은 방금 더한 수량만 빠진다', () => {
  assert.deepEqual(removeAddedQuantity([{ key: 'a', quantity: 5 }], 'a', 2), [{ key: 'a', quantity: 3 }]);
});

test('그 사이 삭제된 항목을 되돌려도 다른 항목은 그대로다', () => {
  const lines = [{ key: 'a', quantity: 1 }];
  assert.deepEqual(removeAddedQuantity(lines, 'gone', 1), lines);
});
