import { NavLink } from 'react-router-dom';
import { useCart } from '../../store/CartContext';
import { pageNavigation } from './pageNavigation';

export function BottomNavigation() {
  const { totalQuantity } = useCart();
  return (
    <nav
      className="absolute inset-x-0 bottom-0 z-40 border-t border-[#e8e1d8] bg-[#faf8f4]/95 px-3 pt-2 backdrop-blur-xl"
      style={{ paddingBottom: 'max(10px, env(safe-area-inset-bottom))' }}
      aria-label="주요 메뉴"
    >
      <ul className="grid h-[78px] grid-cols-4">
        {pageNavigation.map(({ path: to, label, icon: Icon }) => (
          <li
            key={to}
            className="relative before:absolute before:left-0 before:top-1/2 before:h-10 before:-translate-y-1/2 before:border-l before:border-[#d6d3d1] before:content-[''] first:before:hidden"
          >
            <NavLink
              to={to}
              end
              aria-label={to === '/cart' && totalQuantity > 0 ? `장바구니, ${totalQuantity}개 담김` : label}
              className={({ isActive }) =>
                `flex h-full flex-col items-center justify-center gap-1 text-[11px] transition-colors ${
                  isActive ? 'font-semibold text-black' : 'font-medium text-[#756d65]'
                }`
              }
            >
              {({ isActive }) => (
                <>
                  <span className="relative">
                    <Icon active={isActive} />
                    {to === '/cart' && totalQuantity > 0 && (
                      <span key={totalQuantity} aria-hidden="true" className="prebot-cart-badge absolute -right-3 -top-2 flex min-h-5 min-w-5 items-center justify-center rounded-full border-2 border-[#fbf8f2] bg-[#68462e] px-1 text-[10px] font-semibold leading-4 text-white">
                        <span className="prebot-cart-count">{totalQuantity > 99 ? '99+' : totalQuantity}</span>
                      </span>
                    )}
                  </span>
                  <span>{label}</span>
                </>
              )}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}
