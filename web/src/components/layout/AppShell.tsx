import type { ReactNode } from 'react';
import { BottomNavigation } from './BottomNavigation';

interface AppShellProps {
  children: ReactNode;
  withBottomNavigation?: boolean;
}

export function AppShell({ children, withBottomNavigation = true }: AppShellProps) {
  return (
    <main className="prebot-shell">
      {children}
      {withBottomNavigation && <BottomNavigation />}
      <div id="prebot-overlays" className="pointer-events-none absolute inset-0 z-50" />
    </main>
  );
}
