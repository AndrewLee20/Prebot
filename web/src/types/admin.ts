import type { OrderPayload } from '../services/orderService';

export type AdminOrderStatus =
  | 'queued'
  | 'claimed'
  | 'received'
  | 'running'
  | 'completed'
  | 'failed'
  | 'needs_review';

export type AdminEventType = 'received' | 'started' | 'progress' | 'warning' | 'completed' | 'failed';

export interface AdminExecutionEvent {
  eventId: string;
  eventType: AdminEventType;
  reportedAt: string;
  payload: Record<string, unknown>;
}

export interface AdminOrder {
  orderUid: string;
  orderId: number;
  status: AdminOrderStatus;
  receivedAt: string;
  payload: OrderPayload;
  runId: string | null;
  deviceId: string | null;
  executionState: AdminOrderStatus | null;
  executionMode?: 'transport_test' | 'simulation' | 'robot' | null;
  claimedAt: string | null;
  updatedAt: string | null;
  queuePosition?: number | null;
  events: AdminExecutionEvent[];
}

export interface AdminSnapshot {
  serverTime: string;
  queueVersion?: number;
  orders: AdminOrder[];
}

