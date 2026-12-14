export type MenuCategory = 'coffee' | 'ade' | 'tea' | 'food';
export type Temperature = 'ICE' | 'HOT';
export type MenuSize = 'S' | 'BASIC' | 'Tall' | 'Venti';

export const menuSizeLabels: Record<MenuSize, string> = {
  S: 'S',
  BASIC: '기본',
  Tall: 'Tall',
  Venti: 'Venti',
};

export interface MenuItem {
  id: string;
  category: MenuCategory;
  nameKo: string;
  nameEn: string;
  price: number;
  image: string;
  temperatures: Temperature[];
  sizes: MenuSize[];
}

export interface MenuSelection {
  menuId: string;
  dineType: 'FOR_HERE' | 'TO_GO';
  temperature: Temperature;
  size: MenuSize;
  quantity: number;
}
