const { test } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { buildSync } = require('esbuild');

const bundle = buildSync({
  entryPoints: [path.resolve(__dirname, '../src/services/adminBoardStatus.ts')],
  bundle: true,
  platform: 'node',
  format: 'cjs',
  write: false,
});
const compiled = { exports: {} };
new Function('module', 'exports', bundle.outputFiles[0].text)(compiled, compiled.exports);
const { countBoardStatuses, robotSupplies, statusOf } = compiled.exports;

test('로봇 작업 단계에는 지원 규격의 컵만 들어간다', () => {
  const supplies = [{ item: 'cup', size: 'Tall', quantity: 1 }, { item: 'cup', size: 'BASIC', quantity: 1 }, { item: 'straw', quantity: 1 }];
  assert.deepEqual(robotSupplies({ executionMode: 'simulation', payload: { supplies } }), [supplies[0]]);
  assert.deepEqual(robotSupplies({ executionMode: 'transport_test', payload: { supplies } }), []);
});

function order(status, executionMode, events = []) {
  return { status, executionMode, runId: status === 'queued' ? null : 'run-id', events };
}

test('통신 테스트 주문도 로봇 미실행 대기에 포함한다', () => {
  const orders = [order('completed', 'transport_test'), order('received', 'transport_test'), order('queued', null)];
  assert.deepEqual(countBoardStatuses(orders), { waiting: 3, working: 0, done: 0, problem: 0 });
});

test('Jetson 수신만으로 로봇 진행 또는 완료로 표시하지 않는다', () => {
  const received = { eventType: 'received', payload: {} };
  assert.equal(statusOf(order('running', 'robot', [received])), 'received');
  assert.equal(statusOf(order('completed', 'robot', [received])), 'received');
  assert.equal(statusOf(order('running', 'robot', [received, { eventType: 'progress', payload: { robot_executed: true } }])), 'working');
  assert.equal(statusOf(order('completed', 'robot', [received, { eventType: 'progress', payload: { robot_executed: true } }])), 'done');
});

test('실패한 통신 테스트는 확인 필요로 분류한다', () => {
  assert.deepEqual(countBoardStatuses([order('failed', 'transport_test')]), { waiting: 0, working: 0, done: 0, problem: 1 });
});

test('시뮬레이션 실행과 완료를 실제 로봇 실행과 별도로 표시한다', () => {
  const received = { eventType: 'received', payload: {} };
  const progress = { eventType: 'progress', payload: { simulation_executed: true, step_id: 'cup', state: 'in_progress' } };
  assert.equal(statusOf(order('received', 'simulation', [received])), 'simulation');
  assert.equal(statusOf(order('running', 'simulation', [received, progress])), 'simulation');
  assert.equal(statusOf(order('completed', 'simulation', [received, { ...progress, payload: { ...progress.payload, state: 'completed' } }])), 'simulation');
  assert.deepEqual(countBoardStatuses([
    order('received', 'simulation', [received]),
    order('running', 'simulation', [received, progress]),
    order('completed', 'simulation', [received, progress]),
  ]), { waiting: 1, working: 1, done: 1, problem: 0 });
});
