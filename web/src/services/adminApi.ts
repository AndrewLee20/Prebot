import type { AdminOrder, AdminSnapshot } from '../types/admin';

const now = new Date();
const ago = (seconds: number) => new Date(now.getTime() - seconds * 1000).toISOString();

const demoOrders: AdminOrder[] = [
  {
    orderUid: '2c5f8732-f79b-4bbc-9baa-f6bdfa95d081',
    orderId: 24,
    status: 'running',
    receivedAt: ago(198),
    payload: {
      schemaVersion: 1,
      orderUid: '2c5f8732-f79b-4bbc-9baa-f6bdfa95d081',
      orderId: 24,
      orderDate: now.toISOString().slice(0, 10),
      orderTime: '14:32:10',
      orderType: 'takeout',
      supplies: [
        { item: 'cup', size: 'Tall', quantity: 2 },
        { item: 'lid', size: 'Tall', quantity: 2 },
        { item: 'straw', quantity: 2 },
        { item: 'wet_tissue', quantity: 2 },
      ],
      items: [
        { menu: 'Americano', temperature: 'ICE', size: 'Tall', quantity: 1 },
        { menu: 'Vanilla Latte', temperature: 'ICE', size: 'Tall', quantity: 1 },
      ],
    },
    runId: '551395b3-937c-407b-987d-627d127e65fc',
    deviceId: 'prebot-jetson-01',
    executionState: 'running',
    claimedAt: ago(186),
    updatedAt: ago(10),
    events: [
      { eventId: '040c3bb2-588c-4d08-b9de-4706e3c8d009', eventType: 'received', reportedAt: ago(182), payload: {} },
      { eventId: 'f8d4a6ad-622a-481a-9f22-e84245f6c9cc', eventType: 'started', reportedAt: ago(174), payload: {} },
      { eventId: '014620f2-f403-4808-8494-fcb073b9baac', eventType: 'progress', reportedAt: ago(48), payload: { step_id: 'cup', step_label: '컵 준비', state: 'completed', progress: 100 } },
      { eventId: '7e78a6c2-5ccc-47d8-a03a-9c49649766ed', eventType: 'progress', reportedAt: ago(10), payload: { step_id: 'lid', step_label: '뚜껑 준비', state: 'in_progress', progress: 62 } },
    ],
  },
  {
    orderUid: 'd78d7915-a440-47de-8028-52258ea293ea',
    orderId: 25,
    status: 'received',
    receivedAt: ago(116),
    payload: {
      schemaVersion: 1,
      orderUid: 'd78d7915-a440-47de-8028-52258ea293ea',
      orderId: 25,
      orderDate: now.toISOString().slice(0, 10),
      orderTime: '14:33:32',
      orderType: 'for_here',
      supplies: [
        { item: 'cup', size: 'Venti', quantity: 1 },
        { item: 'lid', size: 'Venti', quantity: 1 },
        { item: 'wet_tissue', quantity: 1 },
      ],
      items: [{ menu: 'Café Latte', temperature: 'HOT', size: 'Venti', quantity: 1 }],
    },
    runId: 'd1eb98f2-df5f-4642-8f53-c6178a968d01',
    deviceId: 'prebot-jetson-01',
    executionState: 'received',
    claimedAt: ago(102),
    updatedAt: ago(95),
    events: [{ eventId: '75f85e3c-c5d4-4a9a-96ea-04a195813fee', eventType: 'received', reportedAt: ago(95), payload: {} }],
  },
  {
    orderUid: 'a2f47c8b-15db-4104-a68c-c6382e4f6d78',
    orderId: 26,
    status: 'queued',
    receivedAt: ago(42),
    payload: {
      schemaVersion: 1,
      orderUid: 'a2f47c8b-15db-4104-a68c-c6382e4f6d78',
      orderId: 26,
      orderDate: now.toISOString().slice(0, 10),
      orderTime: '14:34:46',
      orderType: 'takeout',
      supplies: [
        { item: 'cup', size: 'Tall', quantity: 1 },
        { item: 'lid', size: 'Tall', quantity: 1 },
        { item: 'straw', quantity: 1 },
        { item: 'wet_tissue', quantity: 2 },
        { item: 'fork', quantity: 1 },
      ],
      items: [
        { menu: 'Blue Lemon Ade', temperature: 'ICE', size: 'Tall', quantity: 1 },
        { menu: 'Cheesecake', temperature: 'ICE', size: 'S', quantity: 1 },
      ],
    },
    runId: null,
    deviceId: null,
    executionState: null,
    claimedAt: null,
    updatedAt: null,
    events: [],
  },
  {
    orderUid: '85fb8c36-855c-4a80-a262-f56d9f8a907d',
    orderId: 23,
    status: 'completed',
    receivedAt: ago(421),
    payload: {
      schemaVersion: 1,
      orderUid: '85fb8c36-855c-4a80-a262-f56d9f8a907d',
      orderId: 23,
      orderDate: now.toISOString().slice(0, 10),
      orderTime: '14:28:27',
      orderType: 'for_here',
      supplies: [
        { item: 'cup', size: 'Tall', quantity: 1 },
        { item: 'lid', size: 'Tall', quantity: 1 },
        { item: 'wet_tissue', quantity: 1 },
      ],
      items: [{ menu: 'Caramel Macchiato', temperature: 'HOT', size: 'Tall', quantity: 1 }],
    },
    runId: '56308bc2-cc61-44ce-ae04-8f79ac633f60',
    deviceId: 'prebot-jetson-01',
    executionState: 'completed',
    claimedAt: ago(405),
    updatedAt: ago(238),
    events: [{ eventId: '39bff38b-ab5d-4a55-b9b3-9c1bb8309da5', eventType: 'completed', reportedAt: ago(238), payload: {} }],
  },
];

export function createDemoAdminSnapshot(): AdminSnapshot {
  return { serverTime: new Date().toISOString(), orders: demoOrders };
}

export class AdminAuthError extends Error {}

export async function fetchAdminSnapshot(signal?: AbortSignal): Promise<AdminSnapshot> {
  const response = await fetch('/api/v1/admin/orders', { signal, headers: { Accept: 'application/json' }, credentials: 'same-origin' });
  if (response.status === 401) throw new AdminAuthError('관리자 로그인이 만료되었습니다.');
  if (!response.ok) throw new Error(`관리자 API 오류 (${response.status})`);
  const snapshot = await response.json() as AdminSnapshot;
  if (!Array.isArray(snapshot.orders)) throw new Error('관리자 API 응답 형식이 올바르지 않습니다.');
  return snapshot;
}

