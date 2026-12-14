import { useEffect, useMemo, useRef, useState } from 'react';
import { menuItems } from '../data/menu';
import { fetchAdminSnapshot } from '../services/adminApi';
import type { AdminExecutionEvent, AdminOrder, AdminOrderStatus, AdminSnapshot } from '../types/admin';
import '../styles/admin.css';

const pollIntervalMs = 2500;

const statusCopy: Record<AdminOrderStatus, { label: string; short: string }> = {
  queued: { label: '작업 대기', short: '대기' },
  claimed: { label: 'Jetson 전달 중', short: '전달 중' },
  received: { label: 'Jetson 수신 완료', short: '수신 완료' },
  running: { label: '작업 진행 중', short: '진행 중' },
  completed: { label: '작업 완료', short: '완료' },
  failed: { label: '작업 실패', short: '오류' },
  needs_review: { label: '확인 필요', short: '확인 필요' },
};

type DisplayStatus = AdminOrderStatus | 'transport_test';
const displayCopy: Record<DisplayStatus, { label: string; short: string }> = {
  ...statusCopy,
  transport_test: { label: '통신 테스트 · 로봇 미실행', short: '로봇 미실행' },
};

function displayStatus(order: AdminOrder): DisplayStatus {
  if (order.executionMode === 'transport_test') return 'transport_test';
  if (order.executionMode !== 'robot') return order.status === 'queued' ? 'queued' : 'claimed';
  const executed = order.events.some((event) => event.payload.robot_executed === true);
  if (order.status === 'completed' && !executed) return 'received';
  if (order.status === 'running' && !executed) return 'received';
  return order.status;
}

type StageState = 'pending' | 'in_progress' | 'completed' | 'warning';
type Stage = { id: string; label: string; description: string; state: StageState; progress?: number };
type AlertInfo = { key: string; title: string; message: string; orderId: number; severity: 'warning' | 'critical' };

const menuLookup = new Map(menuItems.map((item) => [item.nameEn, item]));
const orderLabel = (order: AdminOrder) => `${String(order.orderId).padStart(2, '0')} · ${order.orderUid.slice(0, 4).toUpperCase()}`;
const itemLabel = (item: AdminOrder['payload']['items'][number]) => `${menuLookup.get(item.menu)?.nameKo ?? item.menu} ${item.size}${item.quantity > 1 ? ` ×${item.quantity}` : ''}`;
const formatter = new Intl.DateTimeFormat('ko-KR', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false });

function Icon({ name, size = 20 }: { name: 'bell' | 'bot' | 'check' | 'clock' | 'cup' | 'error' | 'layers' | 'radio' | 'wifi'; size?: number }) {
  const paths = {
    bell: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9" /><path d="M10 21h4" /></>,
    bot: <><rect x="5" y="7" width="14" height="11" rx="3" /><path d="M12 3v4M8.5 12h.01M15.5 12h.01M9 16h6M3 11v4M21 11v4" /></>,
    check: <path d="m5 12 4 4L19 6" />,
    clock: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3 2" /></>,
    cup: <><path d="M6 4h11l-1 15H8L6 4Z" /><path d="M8 8h8" /></>,
    error: <><path d="M12 3 2.8 19h18.4L12 3Z" /><path d="M12 9v4M12 16h.01" /></>,
    layers: <><path d="m12 3 9 5-9 5-9-5 9-5Z" /><path d="m3 12 9 5 9-5M3 16l9 5 9-5" /></>,
    radio: <><circle cx="12" cy="12" r="2" /><path d="M8.5 8.5a5 5 0 0 0 0 7M15.5 8.5a5 5 0 0 1 0 7M5.7 5.7a9 9 0 0 0 0 12.6M18.3 5.7a9 9 0 0 1 0 12.6" /></>,
    wifi: <><path d="M4 9a12 12 0 0 1 16 0M7 12a7.5 7.5 0 0 1 10 0M10 15a3 3 0 0 1 4 0" /><circle cx="12" cy="19" r=".8" fill="currentColor" stroke="none" /></>,
  };
  return <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths[name]}</svg>;
}

function getStageState(order: AdminOrder, id: string, progressEvents: AdminExecutionEvent[]): Pick<Stage, 'state' | 'progress'> {
  const status = displayStatus(order);
  if (status === 'transport_test') return { state: 'pending' };
  if (status === 'completed') return { state: 'completed', progress: 100 };
  if (order.status === 'failed' || order.status === 'needs_review') return { state: id === 'jetson' ? 'completed' : 'warning' };
  if (id === 'jetson') {
    if (['received', 'running'].includes(order.status)) return { state: 'completed', progress: 100 };
    return { state: order.status === 'claimed' ? 'in_progress' : 'pending' };
  }

  const event = [...progressEvents].reverse().find((entry) => entry.payload.step_id === id);
  if (event) {
    const value = event.payload.state;
    const state: StageState = value === 'completed' || value === 'in_progress' || value === 'warning' ? value : 'pending';
    const progress = typeof event.payload.progress === 'number' ? Math.min(100, Math.max(0, event.payload.progress)) : undefined;
    return { state, progress };
  }
  return { state: 'pending' };
}

function buildStages(order: AdminOrder): Stage[] {
  const progressEvents = order.events.filter((event) => event.eventType === 'progress');
  const supplies = order.payload.supplies;
  const hasCup = supplies.some((item) => item.item === 'cup');
  const hasLid = supplies.some((item) => item.item === 'lid');
  const accessories = supplies.filter((item) => ['straw', 'wet_tissue', 'fork'].includes(item.item));
  const stages: Omit<Stage, 'state' | 'progress'>[] = [
    { id: 'jetson', label: '주문 수신', description: order.executionMode === 'transport_test' ? '통신 테스트 기록 · 로봇 미실행' : order.runId ? `Jetson · ${order.deviceId ?? 'device'}` : 'Jetson 작업 할당 대기' },
    ...(hasCup ? [{ id: 'cup', label: '컵 준비', description: `${supplies.filter((item) => item.item === 'cup').reduce((sum, item) => sum + item.quantity, 0)}개 준비` }] : []),
    ...(hasLid ? [{ id: 'lid', label: '뚜껑 준비', description: `${supplies.filter((item) => item.item === 'lid').reduce((sum, item) => sum + item.quantity, 0)}개 준비` }] : []),
    ...(accessories.length ? [{ id: 'accessory', label: '부자재 준비', description: accessories.map((item) => `${item.item === 'straw' ? '빨대' : item.item === 'fork' ? '포크' : '물티슈'} ${item.quantity}`).join(' · ') }] : []),
    { id: 'handoff', label: '픽업존 이송', description: '완성 주문 전달' },
  ];
  return stages.map((stage) => ({ ...stage, ...getStageState(order, stage.id, progressEvents) }));
}

function latestAlert(orders: AdminOrder[]): AlertInfo | null {
  const candidates: { order: AdminOrder; event: AdminExecutionEvent }[] = [];
  orders.forEach((order) => order.events.filter((event) => event.eventType === 'warning' || event.eventType === 'failed').forEach((event) => candidates.push({ order, event })));
  candidates.sort((a, b) => Date.parse(b.event.reportedAt) - Date.parse(a.event.reportedAt));
  const result = candidates[0];
  if (!result) {
    const failed = orders.find((order) => order.status === 'failed' || order.status === 'needs_review');
    return failed ? { key: `${failed.orderUid}:${failed.status}`, title: '로봇 작업 확인 필요', message: '작업이 중단되었습니다. 로봇과 준비 물품을 확인해 주세요.', orderId: failed.orderId, severity: 'critical' } : null;
  }
  const payload = result.event.payload;
  return {
    key: result.event.eventId,
    title: typeof payload.title === 'string' ? payload.title : result.event.eventType === 'failed' ? '로봇 작업 오류' : '예외 상황 감지',
    message: typeof payload.message === 'string' ? payload.message : '현장 확인이 필요한 상황이 발생했습니다.',
    orderId: result.order.orderId,
    severity: payload.severity === 'critical' || result.event.eventType === 'failed' ? 'critical' : 'warning',
  };
}

function timeSince(date: string | null, now: Date): string {
  if (!date) return '—';
  const seconds = Math.max(0, Math.floor((now.getTime() - Date.parse(date)) / 1000));
  if (seconds < 60) return `${seconds}초 전`;
  return `${Math.floor(seconds / 60)}분 전`;
}

function QueueCard({ order, selected, onSelect }: { order: AdminOrder; selected: boolean; onSelect: () => void }) {
  const display = displayStatus(order);
  const state = displayCopy[display];
  const firstItem = order.payload.items[0];
  const menu = firstItem ? menuLookup.get(firstItem.menu) : undefined;
  const quantity = order.payload.items.reduce((sum, item) => sum + item.quantity, 0);
  return (
    <button className={`admin-queue-card status-${display}${selected ? ' is-selected' : ''}`} onClick={onSelect} aria-pressed={selected}>
      <span className="admin-order-number">{String(order.orderId).padStart(2, '0')}</span>
      <span className="admin-card-thumb">{menu ? <img src={menu.image} alt="" /> : <Icon name="cup" size={25} />}</span>
      <span className="admin-card-copy">
        <strong>{firstItem ? menu?.nameKo ?? firstItem.menu : '주문 정보'}</strong>
        <small>{orderLabel(order)} · {firstItem ? order.payload.items.map((item) => `${item.size}${item.quantity > 1 ? `×${item.quantity}` : ''}`).join(' / ') : `${quantity}개 메뉴`}</small>
      </span>
      <span className="admin-card-status"><i />{state.short}</span>
    </button>
  );
}

export function AdminPage() {
  const [snapshot, setSnapshot] = useState<AdminSnapshot>({ serverTime: new Date().toISOString(), orders: [] });
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [now, setNow] = useState(new Date());
  const [connection, setConnection] = useState<'connecting' | 'online' | 'offline'>('connecting');
  const [receiptNotice, setReceiptNotice] = useState<number | null>(null);
  const [dismissedAlert, setDismissedAlert] = useState<string | null>(null);
  const receivedRuns = useRef(new Set<string>());
  const initialized = useRef(false);

  useEffect(() => {
    document.title = 'Prebot Admin';
    return () => { document.title = 'Prebot'; };
  }, []);

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    let disposed = false;
    let controller: AbortController | null = null;
    const update = async () => {
      controller?.abort();
      controller = new AbortController();
      try {
        const next = await fetchAdminSnapshot(controller.signal);
        if (disposed) return;
        const acknowledged = next.orders.filter((order) => order.runId && order.events.some((event) => event.eventType === 'received'));
        if (initialized.current) {
          const fresh = acknowledged.find((order) => order.runId && !receivedRuns.current.has(order.runId));
          if (fresh) {
            setReceiptNotice(fresh.orderId);
            window.setTimeout(() => setReceiptNotice(null), 4400);
          }
        }
        receivedRuns.current = new Set(acknowledged.flatMap((order) => order.runId ? [order.runId] : []));
        initialized.current = true;
        setSnapshot(next);
        setConnection('online');
        setSelectedId((current) => current && next.orders.some((order) => order.orderUid === current)
          ? current
          : next.orders.find((order) => !['completed', 'transport_test'].includes(displayStatus(order)))?.orderUid ?? next.orders[0]?.orderUid ?? null);
      } catch (error) {
        if (error instanceof DOMException && error.name === 'AbortError') return;
        if (!disposed) setConnection('offline');
      }
    };
    void update();
    const poller = window.setInterval(() => void update(), pollIntervalMs);
    return () => { disposed = true; controller?.abort(); window.clearInterval(poller); };
  }, []);

  const rank: Record<DisplayStatus, number> = { failed: 0, needs_review: 0, running: 1, received: 2, claimed: 3, queued: 4, transport_test: 5, completed: 6 };
  const orders = [...snapshot.orders].sort((a, b) => rank[displayStatus(a)] - rank[displayStatus(b)] || Date.parse(a.receivedAt) - Date.parse(b.receivedAt));
  const selected = orders.find((order) => order.orderUid === selectedId) ?? orders[0] ?? null;
  const stages = useMemo(() => selected ? buildStages(selected) : [], [selected]);
  const alert = useMemo(() => latestAlert(orders), [orders]);
  const visibleAlert = alert && alert.key !== dismissedAlert ? alert : null;
  const activeOrders = orders.filter((order) => !['completed', 'transport_test'].includes(displayStatus(order)));
  const counts = {
    waiting: orders.filter((order) => ['queued', 'claimed', 'received'].includes(displayStatus(order))).length,
    working: orders.filter((order) => displayStatus(order) === 'running').length,
    completed: orders.filter((order) => displayStatus(order) === 'completed').length,
    alerts: orders.filter((order) => order.status === 'failed' || order.status === 'needs_review' || order.events.some((event) => event.eventType === 'warning')).length,
  };
  const deviceOrder = orders.find((order) => order.executionMode === 'robot' && order.deviceId && displayStatus(order) === 'running');
  const progress = selected && displayStatus(selected) === 'transport_test' ? 0 : stages.length ? Math.round((stages.reduce((sum, stage) => sum + (stage.state === 'completed' ? 100 : stage.progress ?? (stage.state === 'in_progress' ? 35 : 0)), 0) / stages.length)) : 0;

  return (
    <main className="admin-dashboard">
      <header className="admin-topbar">
        <div className="admin-brand">
          <span className="admin-brand-mark"><Icon name="bot" size={23} /></span>
          <div><strong>PREBOT</strong><span>ROBOT OPERATIONS</span></div>
        </div>
        <div className="admin-live-state">
          <span className={`admin-live-dot ${connection}`} />
          <div><strong>{connection === 'online' ? '시스템 정상 운영 중' : connection === 'offline' ? '연결 확인 필요' : '연결 중'}</strong><span>2.5초마다 자동 동기화</span></div>
        </div>
        <div className="admin-clock"><strong>{formatter.format(now)}</strong><span>{now.toLocaleDateString('ko-KR', { month: 'long', day: 'numeric', weekday: 'short' })}</span></div>
      </header>

      <section className="admin-summary" aria-label="주문 현황 요약">
        <div className="admin-summary-title"><span>오늘의 주문 흐름</span><strong>{activeOrders.length}건 작업 중</strong></div>
        <div className="admin-metric"><span className="metric-icon wait"><Icon name="clock" /></span><div><strong>{counts.waiting}</strong><span>대기</span></div></div>
        <div className="admin-metric"><span className="metric-icon work"><Icon name="radio" /></span><div><strong>{counts.working}</strong><span>진행</span></div></div>
        <div className="admin-metric"><span className="metric-icon done"><Icon name="check" /></span><div><strong>{counts.completed}</strong><span>완료</span></div></div>
        <div className={`admin-metric${counts.alerts ? ' has-alert' : ''}`}><span className="metric-icon alert"><Icon name="bell" /></span><div><strong>{counts.alerts}</strong><span>확인 필요</span></div></div>
      </section>

      <section className="admin-workspace">
        <section className="admin-panel queue-panel">
          <div className="admin-panel-heading">
            <div><span className="eyebrow">ORDER QUEUE</span><h1>실시간 주문 큐</h1></div>
            <span className="queue-count">{activeOrders.length}</span>
          </div>
          <div className="admin-queue-list">
            {orders.length ? orders.map((order) => <QueueCard key={order.orderUid} order={order} selected={selected?.orderUid === order.orderUid} onSelect={() => setSelectedId(order.orderUid)} />) : (
              <div className="admin-empty"><Icon name="layers" size={30} /><strong>주문을 기다리고 있어요</strong><span>새 주문은 자동으로 표시됩니다.</span></div>
            )}
          </div>
          <div className="admin-auto-note"><span><Icon name="radio" size={16} /></span><p><strong>자동 업데이트 중</strong><small>화면 조작 없이 상태가 계속 반영됩니다.</small></p></div>
        </section>

        <section className="admin-panel detail-panel">
          {selected ? <>
            <div className="detail-head">
              <div className="detail-order-id"><span>ORDER</span><strong>{String(selected.orderId).padStart(2, '0')}</strong></div>
              <div className="detail-title"><span className={`detail-state status-${displayStatus(selected)}`}><i />{displayCopy[displayStatus(selected)].label}</span><h2>{selected.payload.items.map(itemLabel).join(', ')}</h2><p>{orderLabel(selected)} · {selected.payload.orderType === 'takeout' ? '포장' : '매장'} · 메뉴 {selected.payload.items.reduce((sum, item) => sum + item.quantity, 0)}개 · {timeSince(selected.receivedAt, now)} 접수</p></div>
              <div className="detail-progress"><strong>{progress}%</strong><span>전체 진행률</span></div>
            </div>
            <div className="detail-progress-track"><span style={{ width: `${progress}%` }} /></div>
            <div className="stage-list">
              {stages.map((stage, index) => <div className={`stage-row stage-${stage.state}`} key={stage.id}>
                <div className="stage-rail"><span>{stage.state === 'completed' ? <Icon name="check" size={16} /> : index + 1}</span>{index < stages.length - 1 && <i />}</div>
                <div className="stage-copy"><strong>{stage.label}</strong><span>{stage.state === 'completed' ? '완료' : stage.state === 'in_progress' ? stage.id === 'jetson' ? 'Jetson 수신 확인 대기' : '로봇이 작업하고 있어요' : stage.state === 'warning' ? '현장 확인이 필요해요' : stage.description}</span></div>
                <div className="stage-right">
                  {stage.state === 'in_progress' && <><span className="stage-live"><i />진행 중</span>{stage.progress !== undefined && <small>{Math.round(stage.progress)}%</small>}</>}
                  {stage.state === 'completed' && <span className="stage-done">완료</span>}
                  {stage.state === 'pending' && <span className="stage-wait">대기</span>}
                  {stage.state === 'warning' && <span className="stage-warning">확인 필요</span>}
                </div>
              </div>)}
            </div>
          </> : <div className="admin-empty detail-empty"><Icon name="cup" size={34} /><strong>표시할 주문이 없습니다</strong><span>주문이 접수되면 상세 진행 상태가 여기에 나타납니다.</span></div>}
        </section>

        <aside className="admin-sidebar">
          <section className="admin-panel device-panel">
            <div className="side-heading"><span className="eyebrow">DEVICE</span><h2>Jetson 상태</h2></div>
            <div className={`robot-orb${connection === 'online' ? ' online' : ''}`}><span><Icon name="bot" size={34} /></span><i /></div>
            <div className="robot-state"><strong>{connection === 'online' ? deviceOrder ? '작업 수행 중' : '작업 대기 중' : '연결 확인 필요'}</strong><span>{deviceOrder?.deviceId ?? 'prebot-jetson-01'}</span></div>
            <div className="device-stats"><div><span>통신 상태</span><strong className={connection}>{connection === 'online' ? '정상' : '오프라인'}</strong></div><div><span>최근 응답</span><strong>{timeSince(deviceOrder?.updatedAt ?? snapshot.serverTime, now)}</strong></div></div>
          </section>
          <section className={`admin-panel receipt-panel${selected?.events.some((event) => event.eventType === 'received') ? ' acknowledged' : ''}`}>
            <span className="receipt-icon"><Icon name={selected?.events.some((event) => event.eventType === 'received') ? 'check' : 'clock'} size={22} /></span>
            <div><span>주문 전달 상태</span><strong>{selected?.events.some((event) => event.eventType === 'received') ? 'Jetson 수신 확인' : selected?.runId ? 'Jetson 수신 대기' : 'Jetson 할당 대기'}</strong><small>{selected?.executionMode === 'transport_test' ? '통신 테스트 · 로봇 미실행' : selected?.runId ? `Run ${selected.runId.slice(0, 8)}` : '자동으로 재확인 중'}</small></div>
          </section>
          <section className="admin-panel notice-panel">
            <div className="side-heading inline"><div><span className="eyebrow">LIVE ALERTS</span><h2>최근 알림</h2></div><span className={counts.alerts ? 'notice-count alert' : 'notice-count'}>{counts.alerts}</span></div>
            {alert ? <div className="notice-item"><span><Icon name="error" size={18} /></span><p><strong>주문 {String(alert.orderId).padStart(2, '0')} · {alert.title}</strong><small>{alert.message}</small></p></div> : <div className="notice-clear"><span><Icon name="check" size={17} /></span><p><strong>현재 경고 없음</strong><small>모든 작업이 정상이에요.</small></p></div>}
          </section>
        </aside>
      </section>

      {receiptNotice !== null && <div className="admin-toast receipt-toast" role="status"><span><Icon name="check" size={24} /></span><div><strong>주문 {String(receiptNotice).padStart(2, '0')} 수신 확인</strong><p>Jetson이 주문 정보를 정상적으로 받았습니다.</p></div></div>}
      {visibleAlert && <div className={`admin-alert-popup severity-${visibleAlert.severity}`} role="alertdialog" aria-label="예외 상황 경고">
        <span className="alert-popup-icon"><Icon name="error" size={26} /></span>
        <div><span>ORDER {String(visibleAlert.orderId).padStart(2, '0')}</span><strong>{visibleAlert.title}</strong><p>{visibleAlert.message}</p></div>
        <button onClick={() => setDismissedAlert(visibleAlert.key)} aria-label="경고 닫기">확인</button>
      </div>}
    </main>
  );
}

