import { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AdminAuthError, fetchAdminSnapshot } from '../services/adminApi';
import { countBoardStatuses, statusOf, type BoardStatus } from '../services/adminBoardStatus';
import { orderFlowOf } from '../services/orderFlow';
import { OrderFlowSteps } from '../components/order/OrderFlowSteps';
import { menuItems } from '../data/menu';
import type { AdminOrder, AdminSnapshot } from '../types/admin';
import '../styles/admin-board.css';

const menuNames = new Map(menuItems.map((item) => [item.nameEn, item.nameKo]));
const timeFormat = new Intl.DateTimeFormat('ko-KR', { hour: '2-digit', minute: '2-digit', hour12: false });
const labels: Record<BoardStatus, string> = {
  waiting: '작업 대기', assigned: 'Jetson 전달 중', received: 'Jetson 수신',
  working: '로봇 작업 중', done: '작업 완료', problem: '확인 필요', test: '전송 테스트', simulation: '시뮬레이션',
};

type QueueDrag = {
  uid: string;
  pointerId: number;
  startX: number;
  startY: number;
  offsetX: number;
  offsetY: number;
  initialOrder: string[];
  active: boolean;
  timer: number;
};

type QueueDropIndicator = { targetUid: string; insertAfter: boolean; left: number; top: number; height: number };

function orderItems(order: AdminOrder) {
  return order.payload.items.map((item) => `${menuNames.get(item.menu) ?? item.menu} · ${item.size}${item.quantity > 1 ? ` ×${item.quantity}` : ''}`);
}

function statusLabel(order: AdminOrder) {
  if (order.executionMode === 'simulation' && order.events.some((event) => event.eventType === 'completed' && event.payload.no_robot_work === true)) return '로봇 작업 없음';
  return labels[statusOf(order)];
}

function stepRows(order: AdminOrder) {
  const supplies = order.executionMode === 'simulation' || order.executionMode === 'robot'
    ? order.payload.supplies.filter((item) => item.item === 'straw' || (item.item === 'cup' && ['S', 'Tall', 'Venti'].includes(item.size ?? '')))
    : [];
  const rows = [
    { id: 'received', label: '주문 수신', description: order.events.some((event) => event.eventType === 'received') ? 'Jetson 수신 확인' : order.runId ? 'Jetson 응답 대기' : '작업 할당 대기' },
    ...(supplies.some((item) => item.item === 'cup') ? [{ id: 'cup', label: '컵 준비', description: `${supplies.filter((item) => item.item === 'cup').reduce((sum, item) => sum + item.quantity, 0)}개` }] : []),
    ...(supplies.some((item) => item.item === 'straw') ? [{ id: 'straw', label: '빨대 준비', description: `${supplies.filter((item) => item.item === 'straw').reduce((sum, item) => sum + item.quantity, 0)}개` }] : []),
    { id: 'handoff', label: '픽업존 이송', description: '주문 전달' },
  ];
  const completion = [...order.events].reverse().find((event) => event.eventType === 'completed');
  const ignored = Array.isArray(completion?.payload.ignored_supplies)
    ? completion.payload.ignored_supplies.filter((entry): entry is { item: string; size?: string; quantity: number } => !!entry && typeof entry === 'object' && typeof (entry as { item?: unknown }).item === 'string' && typeof (entry as { quantity?: unknown }).quantity === 'number')
    : [];
  const issue = [...order.events].reverse().find((event) => event.eventType === 'warning' || event.eventType === 'failed');
  if (order.executionMode === 'simulation' && order.events.some((event) => event.eventType === 'completed' && event.payload.no_robot_work === true)) {
    return [
      { id: 'received', label: '주문 수신', description: '시뮬레이션 실행기가 주문을 받았습니다.', state: '완료' },
      ...(issue ? [{ id: 'issue', label: issue.payload.blocking === true || issue.eventType === 'failed' ? '보류 사유' : '작업 안내', description: typeof issue.payload.message === 'string' ? issue.payload.message : '확인이 필요한 작업 안내입니다.', state: issue.payload.blocking === true || issue.eventType === 'failed' ? '확인 필요' : '안내' }] : []),
      ...(ignored.length ? [{ id: 'unsupported', label: '시뮬레이션 제외 품목', description: ignored.map((item) => `${item.item}${item.size ? ` ${item.size}` : ''} ${item.quantity}`).join(' · '), state: '제외' }] : []),
      { id: 'no_robot_work', label: '로봇 작업 없음', description: '지원되는 컵 또는 빨대가 없습니다.', state: '완료' },
    ];
  }
  if (ignored.length) rows.splice(rows.length - 1, 0, {
    id: 'unsupported', label: '시뮬레이션 제외 품목',
    description: ignored.map((item) => `${item.item}${item.size ? ` ${item.size}` : ''} ${item.quantity}`).join(' · '),
  });
  if (issue) rows.splice(rows.length - 1, 0, {
    id: 'issue', label: issue.payload.blocking === true || issue.eventType === 'failed' ? '보류 사유' : '작업 안내',
    description: typeof issue.payload.message === 'string' ? issue.payload.message : issue.eventType === 'failed' ? '작업이 실패했습니다.' : '확인이 필요한 작업 안내입니다.',
  });
  const robotEvents = order.events.filter((event) => event.eventType === 'progress' && (order.executionMode === 'simulation' ? event.payload.simulation_executed === true : order.executionMode === 'robot' && event.payload.robot_executed === true));
  return rows.map((row) => {
    const event = [...robotEvents].reverse().find((entry) => entry.payload.step_id === row.id);
    const state = row.id === 'issue' ? issue?.payload.blocking === true || issue?.eventType === 'failed' ? '확인 필요' : '안내'
      : row.id === 'unsupported' ? '제외' : row.id === 'received'
      ? order.events.some((entry) => entry.eventType === 'received') ? '완료' : '대기'
      : order.executionMode === 'simulation' && !robotEvents.length && order.status === 'completed' ? '로봇 작업 없음'
      : statusOf(order) === 'done' || (order.executionMode === 'simulation' && order.status === 'completed') ? '완료'
        : event?.payload.state === 'completed' ? '완료'
          : event?.payload.state === 'in_progress' ? '진행 중' : '대기';
    return { ...row, state };
  });
}

export function AdminBoardPage({ onAuthLost, onLogout }: { onAuthLost: () => void; onLogout: () => void }) {
  const [snapshot, setSnapshot] = useState<AdminSnapshot>({ serverTime: new Date().toISOString(), orders: [] });
  const [connection, setConnection] = useState<'loading' | 'online' | 'offline'>('loading');
  const [now, setNow] = useState(new Date());
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [dismissedWarning, setDismissedWarning] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState('');
  const [deleting, setDeleting] = useState(false);
  const [deletePrompt, setDeletePrompt] = useState<AdminOrder | null>(null);
  const [deleteNotice, setDeleteNotice] = useState(false);
  const [queueDraft, setQueueDraft] = useState<string[] | null>(null);
  const [queueSaving, setQueueSaving] = useState(false);
  const [queueMessage, setQueueMessage] = useState('');
  const [queueConflict, setQueueConflict] = useState(false);
  const [draggedOrderUid, setDraggedOrderUid] = useState<string | null>(null);
  const [dragPosition, setDragPosition] = useState<{ left: number; top: number } | null>(null);
  const [dropIndicator, setDropIndicator] = useState<QueueDropIndicator | null>(null);
  const queueDraftRef = useRef<string[] | null>(null);
  const queueDragRef = useRef<QueueDrag | null>(null);
  const dropIndicatorRef = useRef<QueueDropIndicator | null>(null);
  const suppressCardClickRef = useRef(false);
  const queueSaveRef = useRef<(orderUids: string[]) => Promise<void>>(async () => undefined);
  const [reactivateOrder, setReactivateOrder] = useState<AdminOrder | null>(null);

  const updateQueueDraft = (orderUids: string[] | null) => {
    queueDraftRef.current = orderUids;
    setQueueDraft(orderUids);
  };

  useEffect(() => {
    document.title = 'Prebot Admin';
    const clock = window.setInterval(() => setNow(new Date()), 1000);
    return () => { document.title = 'Prebot'; window.clearInterval(clock); };
  }, []);

  useEffect(() => {
    let stopped = false;
    let controller: AbortController | null = null;
    let requestNumber = 0;
    const load = async () => {
      controller?.abort();
      controller = new AbortController();
      const currentRequest = ++requestNumber;
      try {
        const result = await fetchAdminSnapshot(controller.signal);
        if (!stopped && currentRequest === requestNumber) {
          setConnection('online');
          if (queueDraft) {
            if ((result.queueVersion ?? 0) > (snapshot.queueVersion ?? 0)) setQueueConflict(true);
          } else setSnapshot((current) => (result.queueVersion ?? 0) < (current.queueVersion ?? 0) ? current : result);
        }
      } catch (error) {
        if (!stopped && error instanceof AdminAuthError) onAuthLost();
        else if (!stopped && !(error instanceof DOMException && error.name === 'AbortError')) setConnection('offline');
      }
    };
    void load();
    const poll = window.setInterval(() => void load(), 2500);
    return () => { stopped = true; controller?.abort(); window.clearInterval(poll); };
  }, [onAuthLost, queueDraft, snapshot.queueVersion]);

  const orders = useMemo(() => [...snapshot.orders].sort((a, b) => {
    if (a.status === 'queued' && b.status === 'queued') return (a.queuePosition ?? Number.MAX_SAFE_INTEGER) - (b.queuePosition ?? Number.MAX_SAFE_INTEGER) || Date.parse(a.receivedAt) - Date.parse(b.receivedAt) || a.orderUid.localeCompare(b.orderUid);
    if (a.status === 'queued') return -1;
    if (b.status === 'queued') return 1;
    return Date.parse(b.receivedAt) - Date.parse(a.receivedAt) || b.orderId - a.orderId;
  }), [snapshot]);
  const queuedOrders = orders.filter((order) => order.status === 'queued');
  const draftQueue = queueDraft ?? queuedOrders.map((order) => order.orderUid);
  const boardOrders = useMemo(() => {
    const queued = draftQueue.map((uid) => orders.find((order) => order.orderUid === uid)).filter((order): order is AdminOrder => !!order && order.status === 'queued');
    const queuedIds = new Set(queued.map((order) => order.orderUid));
    return [...queued, ...orders.filter((order) => order.status !== 'queued' && !queuedIds.has(order.orderUid))];
  }, [draftQueue, orders]);
  const dropMessage = useMemo(() => {
    const drag = queueDragRef.current;
    if (!drag || !dropIndicator) return '';
    const remaining = drag.initialOrder.filter((uid) => uid !== drag.uid);
    const targetIndex = remaining.indexOf(dropIndicator.targetUid);
    if (targetIndex < 0) return '';
    const insertIndex = targetIndex + (dropIndicator.insertAfter ? 1 : 0);
    const findOrder = (uid: string | undefined) => uid ? orders.find((order) => order.orderUid === uid) : undefined;
    const previous = findOrder(remaining[insertIndex - 1]);
    const next = findOrder(remaining[insertIndex]);
    const moving = findOrder(drag.uid);
    const orderLabel = (order: AdminOrder) => `주문 ${String(order.orderId).padStart(2, '0')}`;
    const slot = previous && next ? `${orderLabel(previous)}와 ${orderLabel(next)} 사이`
      : previous ? `${orderLabel(previous)} 뒤`
        : next ? `${orderLabel(next)} 앞` : '대기열';
    return moving ? `${orderLabel(moving)}을 ${slot}에 놓습니다.` : '';
  }, [dropIndicator, orders]);
  const selected = orders.find((order) => order.orderUid === selectedId) ?? null;
  const counts = countBoardStatuses(orders);
  const warnings = orders.flatMap((order) => order.events.filter((event) => event.eventType === 'warning' || event.eventType === 'failed').map((event) => ({ order, event })));
  warnings.sort((a, b) => Date.parse(b.event.reportedAt) - Date.parse(a.event.reportedAt));
  const warning = warnings[0];
  const selectedSteps = selected ? stepRows(selected) : [];
  const robotSteps = selectedSteps.filter((step) => step.id !== 'received');
  const latestSimulationProgress = selected?.executionMode === 'simulation'
    ? [...selected.events].reverse().find((event) => event.eventType === 'progress' && event.payload.simulation_executed === true)?.payload.progress
    : undefined;
  const progress = selected?.executionMode === 'simulation'
    ? selected.status === 'completed' ? 100 : typeof latestSimulationProgress === 'number' ? latestSimulationProgress : 0
    : selected && statusOf(selected) !== 'test' && robotSteps.length ? Math.round(robotSteps.filter((step) => step.state === '완료').length / robotSteps.length * 100) : 0;
  const canDelete = (order: AdminOrder) => order.status === 'completed' && order.executionState === 'completed';
  const requestDeleteOrder = (order: AdminOrder) => {
    if (deleting) return;
    if (!canDelete(order)) {
      setDeleteNotice(true);
      return;
    }
    setDeletePrompt(order);
  };
  const deleteOrder = async () => {
    if (!deletePrompt || deleting) return;
    const order = deletePrompt;
    setDeleting(true); setDeleteError('');
    try {
      const response = await fetch(`/api/v1/admin/orders?orderUid=${encodeURIComponent(order.orderUid)}`, { method: 'DELETE', credentials: 'same-origin', headers: { Accept: 'application/json' } });
      if (response.status === 401) { onAuthLost(); return; }
      if (!response.ok) { const body = await response.json().catch(() => null); throw new Error(body?.error?.message ?? '주문을 삭제하지 못했습니다.'); }
      setSnapshot((current) => ({ ...current, orders: current.orders.filter((entry) => entry.orderUid !== order.orderUid) }));
      setSelectedId((current) => current === order.orderUid ? null : current);
      setDeletePrompt(null);
    } catch (error) { setDeleteError(error instanceof Error ? error.message : '주문을 삭제하지 못했습니다.'); }
    finally { setDeleting(false); }
  };

  const saveQueue = async (orderUids: string[]) => {
    setQueueSaving(true); setQueueMessage('');
    try {
      const response = await fetch('/api/v1/admin/queue', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify({ action: 'reorder', expectedVersion: snapshot.queueVersion ?? 1, orderUids }) });
      const body = await response.json().catch(() => null);
      if (response.status === 401) { onAuthLost(); return; }
      if (response.status === 409) {
        const fresh = await fetchAdminSnapshot();
        setSnapshot(fresh); updateQueueDraft(null); setQueueConflict(false);
        setQueueMessage(body?.error?.message ?? '대기열이 바뀌어 최신 순서를 불러왔습니다.');
        return;
      }
      if (!response.ok) throw new Error(body?.error?.message ?? '순서를 저장하지 못했습니다.');
      const fresh = await fetchAdminSnapshot();
      setSnapshot(fresh); updateQueueDraft(null); setQueueConflict(false); setQueueMessage('준비 순서를 저장했습니다.');
    } catch (error) { setQueueMessage(error instanceof Error ? error.message : '순서를 저장하지 못했습니다.'); }
    finally { setQueueSaving(false); }
  };
  queueSaveRef.current = saveQueue;

  const startQueueDrag = (event: React.PointerEvent<HTMLElement>, order: AdminOrder) => {
    if (order.status !== 'queued' || queuedOrders.length < 2 || queueSaving || event.button !== 0
      || (event.target as HTMLElement).closest('button')) return;
    if (queueDragRef.current) window.clearTimeout(queueDragRef.current.timer);
    const cardBounds = event.currentTarget.getBoundingClientRect();
    const initialOrder = [...(queueDraftRef.current ?? draftQueue)];
    const drag: QueueDrag = {
      uid: order.orderUid,
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      offsetX: event.clientX - cardBounds.left,
      offsetY: event.clientY - cardBounds.top,
      initialOrder,
      active: false,
      timer: 0,
    };
    drag.timer = window.setTimeout(() => {
      if (queueDragRef.current !== drag) return;
      drag.active = true;
      setDraggedOrderUid(drag.uid);
      setDragPosition({ left: drag.startX - drag.offsetX, top: drag.startY - drag.offsetY });
      dropIndicatorRef.current = null;
      setDropIndicator(null);
      updateQueueDraft(drag.initialOrder);
      if (event.pointerType === 'touch') navigator.vibrate?.(18);
    }, 300);
    queueDragRef.current = drag;
  };

  useEffect(() => {
    const onPointerMove = (event: PointerEvent) => {
      const drag = queueDragRef.current;
      if (!drag || drag.pointerId !== event.pointerId) return;
      if (!drag.active) {
        if (Math.hypot(event.clientX - drag.startX, event.clientY - drag.startY) > 12) {
          window.clearTimeout(drag.timer);
          queueDragRef.current = null;
        }
        return;
      }
      event.preventDefault();
      setDragPosition({ left: event.clientX - drag.offsetX, top: event.clientY - drag.offsetY });
      const grid = document.querySelector<HTMLElement>('.board-grid');
      const cards = Array.from(grid?.querySelectorAll<HTMLElement>('.board-order-card[data-queue-draggable="true"]') ?? [])
        .filter((card) => card.dataset.orderUid !== drag.uid);
      const hitCard = document.elementFromPoint(event.clientX, event.clientY)?.closest<HTMLElement>('.board-order-card[data-queue-draggable="true"]');
      let target = hitCard && hitCard.dataset.orderUid !== drag.uid ? hitCard : null;
      if (!target && grid) {
        const columnGap = Number.parseFloat(getComputedStyle(grid).columnGap) || 14;
        const rowGap = Number.parseFloat(getComputedStyle(grid).rowGap) || 8;
        let closestDistance = Number.POSITIVE_INFINITY;
        for (const card of cards) {
          const rect = card.getBoundingClientRect();
          const dx = Math.max(rect.left - event.clientX, 0, event.clientX - rect.right);
          const dy = Math.max(rect.top - event.clientY, 0, event.clientY - rect.bottom);
          const distance = Math.hypot(dx, dy);
          if (dx <= columnGap / 2 + 2 && dy <= rowGap / 2 + 2 && distance < closestDistance) {
            target = card;
            closestDistance = distance;
          }
        }
      }
      const targetUid = target?.dataset.orderUid;
      if (!targetUid || !target) {
        if (dropIndicatorRef.current) {
          dropIndicatorRef.current = null;
          setDropIndicator(null);
        }
        return;
      }
      const rect = target.getBoundingClientRect();
      const insertAfter = event.clientX > rect.left + rect.width / 2;
      const remaining = drag.initialOrder.filter((uid) => uid !== drag.uid);
      const targetIndex = remaining.indexOf(targetUid);
      if (targetIndex < 0) return;
      const insertIndex = targetIndex + (insertAfter ? 1 : 0);
      const indicator = insertIndex === 0
        ? { targetUid: remaining[0], insertAfter: false }
        : { targetUid: remaining[insertIndex - 1], insertAfter: true };
      const previousCard = cards.find((card) => card.dataset.orderUid === remaining[insertIndex - 1]);
      const nextCard = cards.find((card) => card.dataset.orderUid === remaining[insertIndex]);
      const previousRect = previousCard?.getBoundingClientRect();
      const nextRect = nextCard?.getBoundingClientRect();
      const columnGap = Number.parseFloat(getComputedStyle(grid ?? document.documentElement).columnGap) || 14;
      let left: number;
      let top: number;
      let height: number;
      if (previousRect && nextRect && Math.abs(previousRect.top - nextRect.top) < 2) {
        left = (previousRect.right + nextRect.left) / 2;
        top = Math.min(previousRect.top, nextRect.top) - 4;
        height = Math.max(previousRect.bottom, nextRect.bottom) - top + 4;
      } else if (nextRect) {
        left = nextRect.left - columnGap / 2;
        top = nextRect.top - 4;
        height = nextRect.height + 8;
      } else if (previousRect) {
        left = previousRect.right + columnGap / 2;
        top = previousRect.top - 4;
        height = previousRect.height + 8;
      } else return;
      const nextIndicator = { ...indicator, left, top, height };
      const current = dropIndicatorRef.current;
      if (current?.targetUid !== nextIndicator.targetUid || current.insertAfter !== nextIndicator.insertAfter
        || Math.abs(current.left - left) > 0.5 || Math.abs(current.top - top) > 0.5 || Math.abs(current.height - height) > 0.5) {
        dropIndicatorRef.current = nextIndicator;
        setDropIndicator(nextIndicator);
      }
    };

    const onPointerUp = (event: PointerEvent) => {
      const drag = queueDragRef.current;
      if (!drag || drag.pointerId !== event.pointerId) return;
      window.clearTimeout(drag.timer);
      queueDragRef.current = null;
      if (!drag.active) return;
      setDraggedOrderUid(null);
      setDragPosition(null);
      const destination = dropIndicatorRef.current;
      dropIndicatorRef.current = null;
      setDropIndicator(null);
      suppressCardClickRef.current = true;
      window.setTimeout(() => { suppressCardClickRef.current = false; }, 0);
      if (!destination) { updateQueueDraft(null); return; }
      const finalOrder = drag.initialOrder.filter((uid) => uid !== drag.uid);
      const targetIndex = finalOrder.indexOf(destination.targetUid);
      if (targetIndex < 0) { updateQueueDraft(null); return; }
      finalOrder.splice(targetIndex + (destination.insertAfter ? 1 : 0), 0, drag.uid);
      if (finalOrder.length === drag.initialOrder.length && finalOrder.some((uid, index) => uid !== drag.initialOrder[index])) {
        void queueSaveRef.current(finalOrder);
      } else updateQueueDraft(null);
    };

    const onPointerCancel = (event: PointerEvent) => {
      const drag = queueDragRef.current;
      if (!drag || drag.pointerId !== event.pointerId) return;
      window.clearTimeout(drag.timer);
      queueDragRef.current = null;
      if (drag.active) {
        setDraggedOrderUid(null);
        setDragPosition(null);
        dropIndicatorRef.current = null;
        setDropIndicator(null);
        updateQueueDraft(null);
      }
    };

    window.addEventListener('pointermove', onPointerMove, { passive: false });
    window.addEventListener('pointerup', onPointerUp);
    window.addEventListener('pointercancel', onPointerCancel);
    return () => {
      window.removeEventListener('pointermove', onPointerMove);
      window.removeEventListener('pointerup', onPointerUp);
      window.removeEventListener('pointercancel', onPointerCancel);
      if (queueDragRef.current) window.clearTimeout(queueDragRef.current.timer);
    };
  }, []);
  const reactivateHeld = async () => {
    if (!reactivateOrder) return;
    const order = reactivateOrder;
    setQueueSaving(true); setQueueMessage('');
    try {
      const response = await fetch('/api/v1/admin/orders/reactivate', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify({ orderUid: order.orderUid, expectedVersion: snapshot.queueVersion ?? 1, confirmRestocked: true }) });
      const body = await response.json().catch(() => null);
      if (response.status === 401) { onAuthLost(); return; }
      if (response.status === 409) { const fresh = await fetchAdminSnapshot(); setSnapshot(fresh); setQueueMessage(body?.error?.message ?? '대기열이 변경됐습니다.'); return; }
      if (!response.ok) throw new Error(body?.error?.message ?? '주문을 다시 대기열에 넣지 못했습니다.');
      setSnapshot(await fetchAdminSnapshot()); setQueueMessage('재고 보충 확인을 반영해 대기열 끝에 추가했습니다.'); setReactivateOrder(null);
    } catch (error) { setQueueMessage(error instanceof Error ? error.message : '재활성화에 실패했습니다.'); }
    finally { setQueueSaving(false); }
  };

  return <main className="admin-board">
    <header className="board-header">
      <div className="board-brand"><img src="/images/Logo_prebot.png" alt="Prebot" /></div>
      <div className="board-header-center">
        <div className={`board-alert-summary ${connection === 'offline' || counts.problem ? 'attention' : ''}`} role="status"><span className="board-alert-icon" aria-hidden="true">{connection === 'offline' || counts.problem ? <svg viewBox="0 0 24 24" fill="none"><path d="M12 3 22 20H2L12 3Z" stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round"/><path d="M12 9v5m0 3h.01" stroke="currentColor" strokeWidth="2" strokeLinecap="round"/></svg> : <i />}</span><div><small>경고</small><strong>{connection === 'offline' ? '데이터 연결 끊김' : counts.problem ? `${counts.problem}건 확인 필요` : '현재 경고 없음'}</strong></div></div>
        </div>
      <div className="board-clock"><div className="board-header-actions"><button className="board-header-action" onClick={() => { window.location.assign('/'); }}>주문 화면</button><button className="board-header-action" onClick={onLogout}>로그아웃</button></div><strong>{timeFormat.format(now)}</strong><small>{now.toLocaleDateString('ko-KR', { month: 'long', day: 'numeric', weekday: 'short' })}</small></div>
    </header>

    <section className="board-system-strip board-overview" aria-label="오늘의 주문 흐름">
      <div className="board-flow"><span>오늘의 주문 흐름</span><div><b>대기 <strong className="board-roll"><span key={counts.waiting}>{counts.waiting}</span></strong></b><b>진행 <strong className="board-roll"><span key={counts.working}>{counts.working}</span></strong></b><b>완료 <strong className="board-roll"><span key={counts.done}>{counts.done}</span></strong></b></div></div>
    </section>

    <section className="board-content">
      <div className="board-content-heading"><div><span>ORDER QUEUE</span><h1>실시간 주문 현황</h1><small className="board-drag-hint" role={draggedOrderUid ? 'status' : undefined}>{draggedOrderUid ? dropMessage || '다른 대기 주문 카드의 앞이나 뒤로 끌어 주세요.' : '대기 주문만 이동할 수 있습니다. 카드를 길게 눌러 끌면 순서가 자동 저장됩니다.'}</small>{(queueConflict || queueMessage) && <small className="board-queue-feedback" role={queueConflict ? 'alert' : 'status'}>{queueConflict ? '대기열이 다른 곳에서 변경됐습니다. 드롭하면 최신 순서와 비교합니다.' : queueMessage}</small>}</div><strong>{orders.length}건</strong></div>
      <div className="board-grid" aria-busy={connection === 'loading'}>
        {connection === 'loading' ? <>
          <span className="board-sr-only" role="status">주문 목록을 불러오는 중입니다.</span>
          {Array.from({ length: 8 }, (_, index) => <div key={index} className="board-order-card board-card-skeleton" aria-hidden="true"><i className="prebot-skeleton" /><i className="prebot-skeleton" /><i className="prebot-skeleton" /></div>)}
        </> : orders.length ? boardOrders.map((order) => {
          const canQueueDrag = order.status === 'queued' && queuedOrders.length > 1;
          return <article key={order.orderUid} data-order-uid={order.orderUid} data-queue-draggable={canQueueDrag ? 'true' : undefined}
          className={`board-order-card board-${statusOf(order)}${canQueueDrag ? ' board-queue-draggable' : ''}${draggedOrderUid === order.orderUid ? ' is-dragging' : ''}`}
          style={draggedOrderUid === order.orderUid && dragPosition ? { left: dragPosition.left, top: dragPosition.top } : undefined}
          onPointerDown={(event) => startQueueDrag(event, order)}
          onClick={() => { if (suppressCardClickRef.current) return; setSelectedId(order.orderUid); }}>
          <div className="board-card-head"><span className="board-card-number">ORDER <strong>{String(order.orderId).padStart(2, '0')}</strong></span><span className={`board-card-status board-${statusOf(order)}`}><i />{statusLabel(order)}</span><button className="board-delete-button" aria-label={`주문 ${order.orderId} 삭제`} title={canDelete(order) ? '주문 삭제' : '모든 작업이 완료된 후에만 삭제할 수 있습니다.'} onClick={(event) => { event.stopPropagation(); requestDeleteOrder(order); }}>삭제</button></div>
          <div className="board-card-body"><strong>{orderItems(order)[0] ?? '주문 정보'}</strong><span>{order.payload.items.length > 1 ? `외 ${order.payload.items.length - 1}종` : `${order.payload.items[0]?.temperature ?? ''} · ${order.payload.orderType === 'takeout' ? '포장' : '매장'}`}</span></div>
          <div className="board-card-foot"><span>{timeFormat.format(new Date(order.receivedAt))}</span><span>{order.payload.items.reduce((sum, item) => sum + item.quantity, 0)}개</span>{order.status === 'needs_review' && <button onClick={(event) => { event.stopPropagation(); setReactivateOrder(order); }}>재고 보충 후 재개</button>}</div>
        </article>;
        }) : <div className="board-no-orders">{connection === 'offline' ? '주문 목록을 불러오지 못했습니다. 자동으로 다시 시도합니다.' : '접수된 주문이 없습니다. 새 주문은 자동으로 표시됩니다.'}</div>}
      </div>
    </section>

    {draggedOrderUid && dropIndicator && createPortal(<div className="board-drop-indicator" aria-hidden="true" style={{ left: dropIndicator.left, top: dropIndicator.top, height: dropIndicator.height }} />, document.body)}

    {selected && <div className="board-dialog-backdrop" onClick={() => setSelectedId(null)}><section className="board-dialog" role="dialog" aria-modal="true" aria-label={`주문 ${selected.orderId} 상세 정보`} onClick={(event) => event.stopPropagation()}>
      <div className="board-dialog-head"><div><span>ORDER {String(selected.orderId).padStart(2, '0')} · {selected.orderUid.slice(0, 8).toUpperCase()}</span><h2>주문 상세 및 작업 진행</h2></div><button onClick={() => setSelectedId(null)} aria-label="상세 창 닫기">×</button></div>
      <div className="board-dialog-meta"><span className={`board-card-status board-${statusOf(selected)}`}><i />{statusLabel(selected)}</span><span>{selected.payload.orderType === 'takeout' ? '포장' : '매장'} · {timeFormat.format(new Date(selected.receivedAt))} 접수</span><strong>{progress}%</strong></div>
      <OrderFlowSteps key={selected.orderUid} orderUid={selected.orderUid} flow={orderFlowOf(selected)} />
      <div className="board-dialog-sections"><div><h3>주문 메뉴</h3><ul className="board-menu-list">{selected.payload.items.map((item, index) => <li key={`${item.menu}-${index}`}><span>{menuNames.get(item.menu) ?? item.menu}</span><strong>{item.temperature} · {item.size} · {item.quantity}개</strong></li>)}</ul></div><div><h3>작업 단계</h3><ol className="board-step-list">{selectedSteps.map((step) => <li key={step.id}><span className={step.state === '완료' ? 'done' : ''}>{step.state === '완료' ? '✓' : '·'}</span><div><strong>{step.label}</strong><small>{step.description}</small></div><em>{step.state}</em></li>)}</ol></div></div>
    </section></div>}

    {reactivateOrder && <div className="board-dialog-backdrop" onClick={() => setReactivateOrder(null)}><section className="board-dialog board-delete-dialog" role="dialog" aria-modal="true" aria-labelledby="reactivate-title" onClick={(event) => event.stopPropagation()}>
      <div className="board-dialog-head"><h2 id="reactivate-title">주문을 다시 대기열에 넣을까요?</h2></div>
      <p className="board-delete-message">재고를 보충하고 안전 상태를 확인한 뒤 진행해 주세요. 주문 {String(reactivateOrder.orderId).padStart(2, '0')}은 대기열 맨 뒤에 추가됩니다.</p>
      <div className="board-delete-dialog-actions"><button className="board-delete-cancel" disabled={queueSaving} onClick={() => setReactivateOrder(null)}>취소</button><button className="board-delete-confirm" disabled={queueSaving} onClick={() => void reactivateHeld()}>{queueSaving ? '처리 중…' : '재개'}</button></div>
    </section></div>}

    {(deleteNotice || deletePrompt) && <div className="board-dialog-backdrop board-delete-backdrop" onClick={() => { setDeleteNotice(false); setDeletePrompt(null); }}><section className="board-dialog board-delete-dialog" role="dialog" aria-modal="true" aria-labelledby="delete-dialog-title" onClick={(event) => event.stopPropagation()}>
      <div className="board-dialog-head"><h2 id="delete-dialog-title">{deleteNotice ? '아직 삭제할 수 없어요' : '주문 내역 삭제'}</h2></div>
      <p className="board-delete-message">{deleteNotice ? '모든 작업이 완료된 후에만 주문 내역을 삭제할 수 있습니다.' : '해당 주문 내역을 삭제할까요?'}</p>
      <div className="board-delete-dialog-actions">{deletePrompt && <button className="board-delete-cancel" onClick={() => setDeletePrompt(null)}>취소</button>}<button className="board-delete-confirm" disabled={deleting} onClick={() => deleteNotice ? setDeleteNotice(false) : void deleteOrder()}>{deleteNotice ? '확인' : deleting ? '삭제 중…' : '예, 삭제'}</button></div>
    </section></div>}

    {deleteError && <div className="board-delete-error" role="alert">{deleteError}<button onClick={() => setDeleteError('')}>닫기</button></div>}

    {warning && warning.event.eventId !== dismissedWarning && <div className="board-warning" role="alertdialog" aria-label="작업 경고"><div className="board-warning-heading"><span aria-hidden="true">!</span><div><small>작업 경고</small><strong>주문 {String(warning.order.orderId).padStart(2, '0')} 확인 필요</strong></div></div><p>{typeof warning.event.payload.message === 'string' ? warning.event.payload.message : '현장 확인이 필요합니다.'}</p><button onClick={() => setDismissedWarning(warning.event.eventId)}>확인했어요</button></div>}
  </main>;
}
