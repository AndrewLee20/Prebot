import { memo, useCallback, useEffect, useState, type ComponentType } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { HomePage } from '../../pages/HomePage';
import { MenuPage } from '../../pages/MenuPage';
import { CartPage } from '../../pages/CartPage';
import { OrdersPage } from '../../pages/OrdersPage';
import { usePageSwipe } from '../../hooks/usePageSwipe';
import { PageActiveContext } from './OverlayPortal';
import { pageNavigation } from './pageNavigation';

const pageComponents: Record<string, ComponentType> = {
  '/': HomePage, '/menu': MenuPage, '/cart': CartPage, '/orders': OrdersPage,
};

const PageScene = memo(function PageScene({ path, active, mounted }: { path: string; active: boolean; mounted: boolean }) {
  const Page = pageComponents[path];
  return (
    <PageActiveContext.Provider value={active}>
      {mounted && <Page />}
    </PageActiveContext.Provider>
  );
});

export function PageDeck({ activeIndex }: { activeIndex: number }) {
  const navigate = useNavigate();
  const location = useLocation();
  const [visited, setVisited] = useState(() => new Set([activeIndex]));
  const [transition, setTransition] = useState<{ current: number; previous: number | null }>({ current: activeIndex, previous: null });
  if (transition.current !== activeIndex) {
    setTransition({ current: activeIndex, previous: transition.current });
  }
  const goToPage = useCallback((index: number) => {
    void navigate(pageNavigation[index].path, { flushSync: true });
  }, [navigate]);
  const { viewportRef, offset, dragging, previewIndex, handlers } = usePageSwipe(activeIndex, pageNavigation.length, goToPage);

  useEffect(() => {
    setVisited((current) => current.has(activeIndex) ? current : new Set([...current, activeIndex]));
  }, [activeIndex]);

  // Keyboard navigation should not leave focus on an offscreen page.
  useEffect(() => {
    const focused = document.activeElement;
    if (focused instanceof HTMLElement && focused.closest('.prebot-route-page[inert]')) {
      viewportRef.current?.focus({ preventScroll: true });
    }
  }, [location.key, viewportRef]);

  return (
    <div ref={viewportRef} data-dragging={dragging} className="prebot-page-deck" aria-label="페이지 콘텐츠" tabIndex={-1} {...handlers}>
      {pageNavigation.map((page, index) => (
        <div
          key={page.path}
          className="prebot-route-page"
          data-active={index === activeIndex}
          data-moving={index === activeIndex || index === transition.previous || index === previewIndex}
          inert={index !== activeIndex}
          aria-hidden={index !== activeIndex}
          style={{
            transform: `translate3d(calc(${Math.sign(index - activeIndex) * 100}% + ${offset}px), 0, 0)`,
            zIndex: index === activeIndex ? 2 : index === transition.previous ? 1 : 0,
          }}
        >
          <PageScene path={page.path} active={index === activeIndex} mounted={visited.has(index) || index === activeIndex || index === previewIndex} />
        </div>
      ))}
    </div>
  );
}
