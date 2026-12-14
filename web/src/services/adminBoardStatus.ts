import type { AdminOrder } from '../types/admin';

export type BoardStatus = 'waiting' | 'assigned' | 'received' | 'working' | 'done' | 'problem' | 'test' | 'simulation';

export function statusOf(order: AdminOrder): BoardStatus {
  if (order.status === 'failed' || order.status === 'needs_review') return 'problem';
  if (order.executionMode === 'transport_test') return 'test';
  if (order.executionMode === 'simulation' && ['claimed', 'received', 'running', 'completed'].includes(order.status)) return 'simulation';
  if (order.executionMode !== 'robot') return order.status === 'queued' ? 'waiting' : 'assigned';
  const robotRan = order.events.some((event) => event.payload.robot_executed === true);
  if (order.status === 'completed' && robotRan) return 'done';
  if (order.status === 'running' && robotRan) return 'working';
  if (order.events.some((event) => event.eventType === 'received')) return 'received';
  return order.runId ? 'assigned' : 'waiting';
}

export function countBoardStatuses(orders: AdminOrder[]) {
  const statuses = orders.map(statusOf);
  return {
    waiting: statuses.filter((status, index) => ['waiting', 'assigned', 'received', 'test'].includes(status)
      || (status === 'simulation' && ['claimed', 'received'].includes(orders[index]?.status ?? ''))).length,
    working: statuses.filter((status, index) => status === 'working' || (status === 'simulation' && orders[index]?.status === 'running')).length,
    done: statuses.filter((status, index) => status === 'done' || (status === 'simulation' && orders[index]?.status === 'completed')).length,
    problem: orders.filter((order, index) => statuses[index] === 'problem' || order.events.some((event) => event.eventType === 'warning')).length,
  };
}

/** 로봇(또는 시뮬레이터)이 작업하는 물품. 지원 규격의 컵만이고 빨대 등은 직원이 챙긴다. */
export function robotSupplies(order: AdminOrder) {
  if (order.executionMode !== 'simulation' && order.executionMode !== 'robot') return [];
  return order.payload.supplies.filter((item) => item.item === 'cup' && ['S', 'Tall', 'Venti'].includes(item.size ?? ''));
}
