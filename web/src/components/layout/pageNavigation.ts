import { CartIcon, HomeIcon, MenuIcon, OrdersIcon } from './icons';

export const pageNavigation = [
  { path: '/', label: '홈', icon: HomeIcon },
  { path: '/menu', label: '메뉴', icon: MenuIcon },
  { path: '/cart', label: '장바구니', icon: CartIcon },
  { path: '/orders', label: '주문내역', icon: OrdersIcon },
] as const;
