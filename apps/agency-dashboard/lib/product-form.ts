/** Builds the API payload for a new catalogue product from flat form state. */

export type ServiceType = "flight" | "train" | "bus" | "hotel" | "tour" | "transfer";

export interface ProductFormState {
  service_type: ServiceType;
  title_fa: string;
  visibility: "public" | "b2b" | "private";
  valid_from: string | null;
  valid_to: string | null;
  refundable: boolean;
  // service-specific (kept flat for the form)
  city_id: string;
  origin_city_id: string;
  destination_city_id: string;
  star_rating: string;
  address: string;
  operator_name: string;
  number: string;
  airline_code: string;
  origin_iata: string;
  destination_iata: string;
  departure_at: string; // datetime-local, Tehran wall-clock time
  arrival_at: string;
  cabin_class: string;
  start_date: string | null;
  end_date: string | null;
  vehicle_type: string;
  max_passengers: string;
  pickup_kind: string;
}

export const EMPTY_PRODUCT: ProductFormState = {
  service_type: "hotel",
  title_fa: "",
  visibility: "public",
  valid_from: null,
  valid_to: null,
  refundable: false,
  city_id: "",
  origin_city_id: "",
  destination_city_id: "",
  star_rating: "",
  address: "",
  operator_name: "",
  number: "",
  airline_code: "",
  origin_iata: "",
  destination_iata: "",
  departure_at: "",
  arrival_at: "",
  cabin_class: "economy",
  start_date: null,
  end_date: null,
  vehicle_type: "",
  max_passengers: "4",
  pickup_kind: "airport",
};

/** Iran has used a fixed UTC+03:30 offset since DST was abolished in 2022. */
export function tehranDateTime(local: string): string | undefined {
  if (!local) return undefined;
  const withSeconds = local.length === 16 ? `${local}:00` : local;
  return `${withSeconds}+03:30`;
}

function nights(a: string, b: string): number {
  return Math.max(0, Math.round((Date.parse(b) - Date.parse(a)) / 86_400_000));
}

function details(f: ProductFormState): Record<string, unknown> {
  switch (f.service_type) {
    case "hotel":
      return {
        city_id: f.city_id,
        star_rating: f.star_rating ? Number(f.star_rating) : undefined,
        address: f.address || undefined,
      };
    case "tour":
      return {
        origin_city_id: f.origin_city_id || undefined,
        destination_city_id: f.destination_city_id,
        start_date: f.start_date,
        end_date: f.end_date,
        duration_nights: f.start_date && f.end_date ? nights(f.start_date, f.end_date) : 0,
      };
    case "transfer":
      return {
        city_id: f.city_id,
        vehicle_type: f.vehicle_type,
        max_passengers: Number(f.max_passengers),
        pickup_kind: f.pickup_kind,
      };
    case "flight":
      return {
        airline_code: f.airline_code.toUpperCase(),
        flight_number: f.number.toUpperCase(),
        origin_iata: f.origin_iata.toUpperCase(),
        destination_iata: f.destination_iata.toUpperCase(),
        departure_at: tehranDateTime(f.departure_at),
        arrival_at: tehranDateTime(f.arrival_at),
        cabin_class: f.cabin_class,
      };
    case "train":
      return {
        operator_name: f.operator_name,
        train_number: f.number,
        origin_city_id: f.origin_city_id,
        destination_city_id: f.destination_city_id,
        departure_at: tehranDateTime(f.departure_at),
        arrival_at: tehranDateTime(f.arrival_at),
      };
    case "bus":
      return {
        operator_name: f.operator_name,
        origin_city_id: f.origin_city_id,
        destination_city_id: f.destination_city_id,
        departure_at: tehranDateTime(f.departure_at),
        arrival_at: tehranDateTime(f.arrival_at),
      };
  }
}

function clean(o: Record<string, unknown>): Record<string, unknown> {
  return Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined && v !== ""));
}

export function toProductPayload(f: ProductFormState): Record<string, unknown> {
  return clean({
    title_fa: f.title_fa.trim(),
    visibility: f.visibility,
    valid_from: f.valid_from,
    valid_to: f.valid_to ?? undefined,
    refundable: f.refundable,
    details: { service_type: f.service_type, ...clean(details(f)) },
  });
}

/** Display helper: integer rials → toman input default and back are done in @travelnet/shared. */
export const PAX_LABELS: Record<string, string> = {
  adult: "بزرگسال",
  child: "کودک",
  infant: "نوزاد",
  unit: "هر واحد",
};
