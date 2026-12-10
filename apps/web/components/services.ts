import { BusFront, Car, Hotel, Map, Plane, TrainFront } from "lucide-react";

export const SERVICES = [
  { key: "flight", label: "پرواز", icon: Plane },
  { key: "train", label: "قطار", icon: TrainFront },
  { key: "bus", label: "اتوبوس", icon: BusFront },
  { key: "hotel", label: "هتل", icon: Hotel },
  { key: "tour", label: "تور", icon: Map },
  { key: "transfer", label: "ترانسفر", icon: Car },
] as const;

export type ServiceKey = (typeof SERVICES)[number]["key"];
