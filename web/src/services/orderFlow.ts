import type { AdminOrder } from '../types/admin';
import { statusOf } from './adminBoardStatus';

export type FlowStepState = 'done' | 'current' | 'pending' | 'failed';

export interface OrderFlow {
  steps: { label: string; state: FlowStepState }[];
  /** 진행 막대가 채워지는 비율 (0~1) */
  ratio: number;
}

const labels = ['접수', '전달', '로봇 작업 중', '완료'];
const last = labels.length - 1;

/** 기존 보드 상태를 접수 → 전달 → 로봇 작업 중 → 완료/실패 단계로 바꿔 보여준다. */
export function orderFlowOf(order: AdminOrder): OrderFlow {
  const status = statusOf(order);
  const simulation = order.executionMode === 'simulation';
  // 시뮬레이션은 실제 로봇이 움직인 것처럼 보이지 않게 이름을 바꾼다.
  const names = simulation ? labels.map((label, index) => index === 2 ? '시뮬레이션 중' : label) : labels;

  if (status === 'problem') {
    const ran = order.events.some((event) => (simulation ? event.payload.simulation_executed : event.payload.robot_executed) === true);
    const reached = ran ? 2 : order.runId ? 1 : 0;
    return {
      steps: names.map((label, index) => index === last
        ? { label: order.status === 'needs_review' ? '확인 필요' : '실패', state: 'failed' }
        : { label, state: index <= reached ? 'done' : 'pending' }),
      ratio: reached / last,
    };
  }

  const done = status === 'done' || (status === 'simulation' && order.status === 'completed');
  const working = status === 'working' || (status === 'simulation' && order.status === 'running');
  const current = done ? last : working ? 2 : status === 'waiting' ? 0 : 1;
  return {
    steps: names.map((label, index) => ({
      label,
      state: done || index < current ? 'done' : index === current ? 'current' : 'pending',
    })),
    ratio: current / last,
  };
}
