// Typed client for the HofPreis FastAPI backend.

export interface Price {
  price: number;
  unit_price: number | null;
  unit_price_unit: string | null;
  is_promotion: boolean;
  observation_date: string | null;
  price_scope: string;
  region: string | null;
  source: string;
  source_detail: string | null;
  verification_status: string;
}

export interface Product {
  id: number;
  name: string;
  brand: string | null;
  ean: string | null;
  chain: string;
  category: string | null;
  package: string | null;
  image_url: string | null;
  latest_price: Price | null;
  score: number | null;
}

export interface SearchResponse {
  query: string;
  expanded_terms: string[];
  total: number;
  results: Product[];
}

export interface ChainSummary {
  chain: string;
  cheapest: Product | null;
  cheapest_unit_price: number | null;
  unit: string | null;
  matches: number;
}

export interface CompareResponse {
  query: string;
  note: string;
  chains: ChainSummary[];
}

export interface Source {
  name: string;
  source_type: string;
  url: string | null;
  licence: string | null;
  coverage_note: string | null;
  last_successful_import: string | null;
  price_count: number;
}

export interface Stats {
  products: number;
  price_observations: number;
  chains: number;
  promotions: number;
  oldest_observation: string | null;
  newest_observation: string | null;
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${res.status} ${res.statusText}`);
  return res.json() as Promise<T>;
}

export const api = {
  search: (q: string, chain?: string) =>
    get<SearchResponse>(`/api/products/search?q=${encodeURIComponent(q)}&limit=60${chain ? `&chain=${encodeURIComponent(chain)}` : ""}`),
  compare: (q: string) => get<CompareResponse>(`/api/prices/compare?q=${encodeURIComponent(q)}`),
  product: (id: number) => get<Product>(`/api/products/${id}`),
  history: (id: number) => get<Price[]>(`/api/products/${id}/history`),
  sources: () => get<Source[]>("/api/sources"),
  stats: () => get<Stats>("/api/stats"),
};

export const euro = (n: number) =>
  new Intl.NumberFormat("de-DE", { style: "currency", currency: "EUR" }).format(n);

export const unitLabel = (u: string | null) => (u === "piece" ? "pc" : u ?? "");
