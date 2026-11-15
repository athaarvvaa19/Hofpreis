import { useEffect, useState } from "react";

// The basket lives in the browser (localStorage), not on the server. Every storage access is wrapped in try/catch:
// private windows or blocked site data must not break the page, the basket then only lives in memory.
export interface BasketItem { id: string; label: string; query?: string; product_id?: number; product_group_id?: number; quantity: number }

const KEY = "hofpreis.basket.v1";
let memory: BasketItem[] | null = null;
const listeners = new Set<() => void>();

function read(): BasketItem[] {
  if (memory) return memory;
  try { const raw = localStorage.getItem(KEY); memory = raw ? (JSON.parse(raw) as BasketItem[]) : []; } catch { memory = []; }
  return memory;
}
function write(items: BasketItem[]) {
  memory = items;
  try { localStorage.setItem(KEY, JSON.stringify(items)); } catch { /* storage unavailable: keep in memory only */ }
  listeners.forEach((l) => l());
}

export const basketActions = {
  add(item: Omit<BasketItem, "id" | "quantity">, quantity = 1) {
    const items = read();
    const id = item.product_id ? `p${item.product_id}` : item.product_group_id ? `g${item.product_group_id}` : `q${(item.query ?? "").toLowerCase()}`;
    const found = items.find((i) => i.id === id);
    write(found ? items.map((i) => (i.id === id ? { ...i, quantity: Math.min(99, i.quantity + quantity) } : i)) : [...items, { ...item, id, quantity }]);
  },
  setQuantity(id: string, quantity: number) { write(read().map((i) => (i.id === id ? { ...i, quantity: Math.max(1, Math.min(99, quantity || 1)) } : i))); },
  remove(id: string) { write(read().filter((i) => i.id !== id)); },
  clear() { write([]); },
};

export function useBasket(): BasketItem[] {
  const [items, setItems] = useState<BasketItem[]>(read);
  useEffect(() => { const l = () => setItems([...read()]); listeners.add(l); return () => { listeners.delete(l); }; }, []);
  return items;
}
