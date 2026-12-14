const { test } = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');
const { buildSync } = require('esbuild');

const bundle = buildSync({
  entryPoints: [path.resolve(__dirname, '../src/services/orderFlow.ts')],
  bundle: true,
  platform: 'node',
  format: 'cjs',
  write: false,
});
const compiled = { exports: {} };
new Function('module', 'exports', bundle.outputFiles[0].text)(compiled, compiled.exports);
const { orderFlowOf } = compiled.exports;

function order(status, executionMode = 'robot', events = []) {
  return { status, executionMode, runId: status === 'queued' ? null : 'run-id', events };
}
const received = { eventType: 'received', payload: {} };
const robot = { eventType: 'progress', payload: { robot_executed: true } };
const states = (flow) => flow.steps.map((step) => step.state);

test('대기 주문은 접수 단계에 있다', () => {
  const flow = orderFlowOf(order('queued', null));
  assert.deepEqual(flow.steps.map((step) => step.label), ['접수', '전달', '로봇 작업 중', '완료']);
  assert.deepEqual(states(flow), ['current', 'pending', 'pending', 'pending']);
  assert.equal(flow.ratio, 0);
});

test('Jetson에 할당·수신된 주문과 통신 테스트는 전달 단계에 머문다', () => {
  for (const value of [order('claimed'), order('received', 'robot', [received]), order('completed', 'transport_test', [received])]) {
    assert.deepEqual(states(orderFlowOf(value)), ['done', 'current', 'pending', 'pending']);
  }
});

test('로봇이 실제로 움직이면 작업 중 단계가 된다', () => {
  const flow = orderFlowOf(order('running', 'robot', [received, robot]));
  assert.deepEqual(states(flow), ['done', 'done', 'current', 'pending']);
  assert.equal(flow.ratio, 2 / 3);
});

test('완료되면 모든 단계가 체크된다', () => {
  const flow = orderFlowOf(order('completed', 'robot', [received, robot]));
  assert.deepEqual(states(flow), ['done', 'done', 'done', 'done']);
  assert.equal(flow.ratio, 1);
});

test('작업 중 실패하면 도달한 단계까지만 채우고 마지막 단계를 실패로 표시한다', () => {
  const flow = orderFlowOf(order('failed', 'robot', [received, robot]));
  assert.deepEqual(states(flow), ['done', 'done', 'done', 'failed']);
  assert.equal(flow.steps[3].label, '실패');
  assert.equal(flow.ratio, 2 / 3);
});

test('로봇이 움직이기 전에 실패하면 작업 단계는 지나지 않은 것으로 둔다', () => {
  const flow = orderFlowOf(order('failed', 'robot', [received]));
  assert.deepEqual(states(flow), ['done', 'done', 'pending', 'failed']);
  assert.equal(flow.ratio, 1 / 3);
});

test('needs_review는 실패 대신 확인 필요로 표시한다', () => {
  assert.equal(orderFlowOf(order('needs_review')).steps[3].label, '확인 필요');
});

test('시뮬레이션 주문은 실행 상태를 따라가되 로봇 작업으로 표시하지 않는다', () => {
  assert.deepEqual(states(orderFlowOf(order('received', 'simulation', [received]))), ['done', 'current', 'pending', 'pending']);
  const running = orderFlowOf(order('running', 'simulation', [received]));
  assert.deepEqual(states(running), ['done', 'done', 'current', 'pending']);
  assert.equal(running.steps[2].label, '시뮬레이션 중');
  assert.deepEqual(states(orderFlowOf(order('completed', 'simulation', [received]))), ['done', 'done', 'done', 'done']);
});

test('시뮬레이션 실행 중 보류되면 실행 단계까지 채운다', () => {
  const simulated = { eventType: 'progress', payload: { simulation_executed: true } };
  const flow = orderFlowOf(order('needs_review', 'simulation', [received, simulated]));
  assert.deepEqual(states(flow), ['done', 'done', 'done', 'failed']);
  assert.equal(flow.steps[2].label, '시뮬레이션 중');
});
