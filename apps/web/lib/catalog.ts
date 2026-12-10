import type { Schemas } from "@travelnet/contracts";

export type Product = Schemas["ProductOut"];
export type City = Schemas["CityOut"];
export type Quote = Schemas["QuoteOut"];
export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

const API = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

/** Server-side read of public catalogue endpoints. Returns null when the API is unreachable. */
export async function catalogGet<T>(
  path: string,
): Promise<{ ok: true; data: T } | { ok: false; status: number }> {
  try {
    const res = await fetch(`${API}/api/v1${path}`, { cache: "no-store" });
    if (!res.ok) return { ok: false, status: res.status };
    return { ok: true, data: (await res.json()) as T };
  } catch {
    return { ok: false, status: 502 };
  }
}

export async function findCity(text: string): Promise<City | null> {
  const t = text.trim();
  if (t.length < 2) return null;
  if (/^[A-Za-z]{3}$/.test(t)) {
    const r = await catalogGet<City[]>(`/reference/cities?has_airport=true`);
    if (r.ok) return r.data.find((c) => c.iata_code === t.toUpperCase()) ?? null;
  }
  const r = await catalogGet<City[]>(`/reference/cities?q=${encodeURIComponent(t)}`);
  return r.ok ? (r.data[0] ?? null) : null;
}

/** Translate the home-page search form into catalogue filters. */
export async function searchCatalog(sp: {
  service: string;
  origin: string;
  destination: string;
  date: string;
}): Promise<{ ok: true; data: Page<Product> } | { ok: false; status: number }> {
  const q = new URLSearchParams({ service_type: sp.service, page_size: "30" });
  if (/^\d{4}-\d{2}-\d{2}$/.test(sp.date)) q.set("on", sp.date);
  const [o, d] = await Promise.all([findCity(sp.origin), findCity(sp.destination)]);
  if (sp.service === "flight") {
    if (o?.iata_code) q.set("origin_iata", o.iata_code);
    if (d?.iata_code) q.set("destination_iata", d.iata_code);
    else if (sp.destination.trim()) q.set("q", sp.destination.trim());
  } else if (sp.service === "train" || sp.service === "bus") {
    if (o) q.set("origin_city_id", o.id);
    if (d) q.set("destination_city_id", d.id);
  } else if (d) {
    q.set("city_id", d.id);
  } else if (sp.destination.trim()) {
    q.set("q", sp.destination.trim());
  }
  return catalogGet<Page<Product>>(`/catalog/products?${q.toString()}`);
}
