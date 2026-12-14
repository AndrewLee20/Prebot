import { useCallback, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { PageContent } from '../components/layout/PageContent';
import { CategoryTabs } from '../components/menu/CategoryTabs';
import { MenuGrid } from '../components/menu/MenuGrid';
import { MenuOptionModal } from '../components/menu/MenuOptionModal';
import { CartToast, type CartNotice } from '../components/common/CartToast';
import { menuItems } from '../data/menu';
import { useCart } from '../store/CartContext';
import type { MenuCategory, MenuItem, MenuSelection } from '../types/menu';

export function MenuPage() {
  const navigate = useNavigate();
  const { addItem } = useCart();
  const [activeCategory, setActiveCategory] = useState<MenuCategory>('coffee');
  const [selectedMenu, setSelectedMenu] = useState<MenuItem | null>(null);
  const [notice, setNotice] = useState<CartNotice | null>(null);
  const noticeId = useRef(0);
  const dismissNotice = useCallback(() => setNotice(null), []);

  const visibleItems = useMemo(
    () => menuItems.filter((item) => item.category === activeCategory),
    [activeCategory],
  );

  const handleOptionSubmit = (selection: MenuSelection) => {
    const undo = addItem(selection);
    setSelectedMenu(null);
    if (!undo) return;
    setNotice({
      id: ++noticeId.current,
      message: '장바구니에 담았어요.',
      onUndo: () => {
        undo();
        setNotice({ id: ++noticeId.current, message: '담기를 취소했어요.' });
      },
    });
  };

  return (
    <>
      <PageContent className="px-5 pb-6">
        <CategoryTabs activeCategory={activeCategory} onChange={setActiveCategory} />
        <div className="pt-4">
          <MenuGrid items={visibleItems} onSelect={setSelectedMenu} />
        </div>
      </PageContent>

      <MenuOptionModal item={selectedMenu} onClose={() => setSelectedMenu(null)} onSubmit={handleOptionSubmit} />
      <CartToast notice={notice} onDismiss={dismissNotice} onViewCart={() => navigate('/cart')} />
    </>
  );
}
