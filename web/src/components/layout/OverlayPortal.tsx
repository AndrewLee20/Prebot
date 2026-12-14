import { createContext, useContext, type ReactNode } from 'react';
import { createPortal } from 'react-dom';

export const PageActiveContext = createContext(true);

/** Keep dialogs outside the moving pages, above the stationary navigation. */
export function OverlayPortal({ children }: { children: ReactNode }) {
  const active = useContext(PageActiveContext);
  if (!active) return null;
  const host = typeof document !== 'undefined' ? document.getElementById('prebot-overlays') : null;
  return host ? createPortal(children, host) : children;
}
