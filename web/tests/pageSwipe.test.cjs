const { test } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { buildSync } = require('esbuild');

const bundle = buildSync({
  entryPoints: [path.resolve(__dirname, '../src/components/layout/swipeRules.ts')],
  bundle: true, platform: 'node', format: 'cjs', write: false,
});
const compiled = { exports: {} };
new Function('module', 'exports', bundle.outputFiles[0].text)(compiled, compiled.exports);
const { adjacentPage, isHorizontalSwipe, shouldCompleteSwipe } = compiled.exports;

test('좌우 스와이프는 홈 → 메뉴 → 장바구니 → 주문내역 순서로 한 화면만 이동한다', () => {
  assert.equal(adjacentPage(0, -100, 4), 1);
  assert.equal(adjacentPage(1, -100, 4), 2);
  assert.equal(adjacentPage(2, -100, 4), 3);
  assert.equal(adjacentPage(3, 100, 4), 2);
  assert.equal(adjacentPage(2, 100, 4), 1);
  assert.equal(adjacentPage(1, 100, 4), 0);
});

test('첫 화면과 마지막 화면에서는 반대 끝으로 순환하지 않는다', () => {
  assert.equal(adjacentPage(0, 100, 4), 0);
  assert.equal(adjacentPage(3, -100, 4), 3);
  assert.equal(adjacentPage(2, 0, 4), 2);
});

test('짧은 터치나 세로·대각선 스크롤은 가로 이동으로 잡지 않는다', () => {
  assert.equal(isHorizontalSwipe(8, 0), false);
  assert.equal(isHorizontalSwipe(20, 100), false);
  assert.equal(isHorizontalSwipe(80, 80), false);
  assert.equal(isHorizontalSwipe(-80, 20), true);
});

test('작은 화면에서도 충분히 드래그해야 이동하고 짧은 드래그는 제자리로 돌아온다', () => {
  assert.equal(shouldCompleteSwipe(75, 320, 600), true);
  assert.equal(shouldCompleteSwipe(-95, 430, 600), true);
  assert.equal(shouldCompleteSwipe(50, 430, 600), false);
});

test('빠른 플릭은 짧아도 이동하지만 미세한 흔들림은 이동하지 않는다', () => {
  assert.equal(shouldCompleteSwipe(-45, 430, 80), true);
  assert.equal(shouldCompleteSwipe(20, 430, 20), false);
  assert.equal(shouldCompleteSwipe(-45, 430, 500), false);
});
