import { OverlayPortal } from '../layout/OverlayPortal';
import { useEffect, useState } from 'react';
import { useAnimatedPresence } from '../../hooks/useAnimatedPresence';

export interface CartNotice {
  id: number;
  message: string;
  onUndo?: () => void;
}

interface CartToastProps {
  notice: CartNotice | null;
  onDismiss: () => void;
  onViewCart: () => void;
}

export function CartToast({ notice, onDismiss, onViewCart }: CartToastProps) {
  const { content, isOpen } = useAnimatedPresence(notice);
  const [paused, setPaused] = useState(false);

  // 터치 기기에서는 mouseleave가 오지 않으므로 새 알림마다 일시정지를 푼다.
  useEffect(() => setPaused(false), [notice?.id]);

  useEffect(() => {
    if (!notice || paused) return;
    const timer = window.setTimeout(onDismiss, 5000);
    return () => window.clearTimeout(timer);
  }, [notice, paused, onDismiss]);

  if (!content) return null;

  return (
    <OverlayPortal>
      <div className="prebot-toast-position pointer-events-none absolute inset-x-0 z-[60] px-4">
        <div
          data-state={isOpen ? 'open' : 'closed'}
          inert={!isOpen}
          className="prebot-toast pointer-events-auto flex items-center gap-2 rounded-2xl bg-[#332820] py-3 pl-4 pr-2 text-[#fffaf4] shadow-prebot-soft"
          onMouseEnter={() => setPaused(true)}
          onMouseLeave={() => setPaused(false)}
          onFocusCapture={() => setPaused(true)}
          onBlurCapture={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget)) setPaused(false);
          }}
        >
          <span aria-hidden="true" className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-[#fffaf4]/15 text-xs">✓</span>
          <p role="status" aria-live="polite" aria-atomic="true" className="min-w-0 flex-1 break-keep text-[13px] leading-5">
            {content.message}
          </p>
          <div className="flex shrink-0 items-center">
            {content.onUndo && (
              <>
                <button type="button" onClick={content.onUndo} className="flex min-h-11 items-center gap-1 rounded-lg px-1.5 text-xs font-semibold text-[#efc9a0] active:bg-[#fffaf4]/10">
                  <svg aria-hidden="true" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" className="h-3.5 w-3.5">
                    <path d="M6 3 3 6l3 3" />
                    <path d="M3 6h6.5a3.5 3.5 0 0 1 0 7H7" />
                  </svg>
                  되돌리기
                </button>
                <span aria-hidden="true" className="mx-0.5 h-3.5 w-px bg-[#fffaf4]/20" />
              </>
            )}
            <button type="button" onClick={onViewCart} className="min-h-11 rounded-lg px-1.5 text-xs font-semibold text-[#fffaf4] active:bg-[#fffaf4]/10">
              장바구니
            </button>
          </div>
          <button type="button" onClick={onDismiss} aria-label="알림 닫기" className="grid h-11 w-8 shrink-0 place-items-center text-xl text-[#fffaf4]/70">×</button>
        </div>
      </div>
    </OverlayPortal>
  );
}
