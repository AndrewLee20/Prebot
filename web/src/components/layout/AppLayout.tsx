import { useLocation } from 'react-router-dom';
import { AdminAccessPage } from '../../pages/AdminAccessPage';
import { NotFoundPage } from '../../pages/NotFoundPage';
import { AppShell } from './AppShell';
import { PageDeck } from './PageDeck';
import { pageNavigation } from './pageNavigation';

export function AppLayout() {
  const { pathname } = useLocation();
  const normalizedPath = pathname.replace(/\/+$/, '') || '/';
  if (normalizedPath === '/admin') return <AdminAccessPage />;
  const activeIndex = pageNavigation.findIndex((page) => page.path === normalizedPath);

  return (
    <AppShell withBottomNavigation={activeIndex >= 0}>
      {activeIndex >= 0 ? <PageDeck activeIndex={activeIndex} /> : <NotFoundPage />}
    </AppShell>
  );
}
