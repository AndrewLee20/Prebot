import { useEffect, useState, type CSSProperties } from 'react';
import type { OrderFlow } from '../../services/orderFlow';

/** 같은 주문의 축하는 화면을 새로 열기 전까지 한 번만 보여준다. */
const celebrated = new Set<string>();
const confettiColors = ['#77563d', '#d9a066', '#efc9a0', '#6f9a7c', '#c9735a'];

export function OrderFlowSteps({ orderUid, flow }: { orderUid: string; flow: OrderFlow }) {
  const completed = flow.steps.every((step) => step.state === 'done');
  const [celebrating, setCelebrating] = useState(false);

  useEffect(() => {
    if (!completed || celebrated.has(orderUid)) return;
    celebrated.add(orderUid);
    setCelebrating(true);
  }, [completed, orderUid]);

  const failed = flow.steps.some((step) => step.state === 'failed');

  return (
    <div className="board-flow-steps" data-failed={failed}>
      <div className="board-flow-track" aria-hidden="true">
        <div style={{ transform: `scaleX(${flow.ratio})` }} />
      </div>
      <ol aria-label="주문 진행 단계">
        {flow.steps.map((step, index) => (
          <li key={index} data-state={step.state} aria-current={step.state === 'current' ? 'step' : undefined}>
            {/* 상태가 바뀌면 다시 마운트되어 체크 애니메이션이 한 번 재생된다. */}
            <span key={step.state} aria-hidden="true">
              {step.state === 'done' ? (
                <svg viewBox="0 0 16 16" fill="none"><path pathLength="1" d="M3.5 8.5 6.5 11.5 12.5 5" /></svg>
              ) : step.state === 'failed' ? '!' : index + 1}
            </span>
            <strong>{step.label}</strong>
            <em className="board-sr-only">{step.state === 'done' ? '완료됨' : step.state === 'current' ? '진행 중' : step.state === 'failed' ? '문제 발생' : '대기'}</em>
          </li>
        ))}
      </ol>
      {celebrating && completed && (
        <div className="board-confetti" aria-hidden="true">
          {Array.from({ length: 28 }, (_, index) => (
            <i
              key={index}
              style={{
                background: confettiColors[index % confettiColors.length],
                '--x': `${((index * 53) % 200) - 150}px`,
                '--y': `${60 + ((index * 37) % 130)}px`,
                '--turn': `${((index * 97) % 720) - 360}deg`,
                animationDelay: `${(index % 7) * 25}ms`,
              } as CSSProperties}
            />
          ))}
        </div>
      )}
    </div>
  );
}
