"use client";

import { Button, JalaliDatePicker, cn } from "@travelnet/ui";
import { Search } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { SERVICES, type ServiceKey } from "./services";

export function validateSearch(s: {
  service: ServiceKey;
  origin: string;
  destination: string;
  date: string | null;
}): Record<string, string> {
  const e: Record<string, string> = {};
  const needsOrigin = s.service !== "hotel" && s.service !== "tour";
  if (needsOrigin && s.origin.trim().length < 2) e.origin = "مبدا را وارد کنید";
  if (s.destination.trim().length < 2) e.destination = "مقصد را وارد کنید";
  if (needsOrigin && s.origin.trim() && s.origin.trim() === s.destination.trim())
    e.destination = "مبدا و مقصد نمی‌توانند یکسان باشند";
  if (!s.date) e.date = "تاریخ را انتخاب کنید";
  return e;
}

export function SearchPanel() {
  const router = useRouter();
  const [service, setService] = useState<ServiceKey>("flight");
  const [origin, setOrigin] = useState("");
  const [destination, setDestination] = useState("");
  const [date, setDate] = useState<string | null>(null);
  const [passengers, setPassengers] = useState(1);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const todayISO = new Date().toISOString().slice(0, 10);
  const needsOrigin = service !== "hotel" && service !== "tour";

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const errs = validateSearch({ service, origin, destination, date });
    setErrors(errs);
    if (Object.keys(errs).length) return;
    const q = new URLSearchParams({
      service,
      destination,
      date: date!,
      passengers: String(passengers),
    });
    if (needsOrigin) q.set("origin", origin);
    router.push(`/search?${q.toString()}`);
  };

  return (
    <form
      onSubmit={submit}
      noValidate
      className="border-border bg-surface shadow-float rounded-xl border p-4 md:p-6"
      aria-label="جستجوی سفر"
    >
      <div role="tablist" aria-label="نوع خدمت" className="mb-5 flex gap-1 overflow-x-auto">
        {SERVICES.map((s) => (
          <button
            key={s.key}
            type="button"
            role="tab"
            aria-selected={service === s.key}
            onClick={() => setService(s.key)}
            className={cn(
              "flex shrink-0 items-center gap-2 rounded-md px-4 py-2 text-sm transition-colors",
              service === s.key
                ? "bg-primary text-primary-fg"
                : "text-fg-muted hover:bg-surface-muted",
            )}
          >
            <s.icon className="size-4" aria-hidden />
            {s.label}
          </button>
        ))}
      </div>
      <div className="grid gap-4 md:grid-cols-[1fr_1fr_1fr_8rem_auto] md:items-start">
        {needsOrigin ? (
          <label className="flex flex-col gap-1.5 text-sm font-medium">
            مبدا
            <input
              value={origin}
              onChange={(e) => setOrigin(e.target.value)}
              placeholder="مثلاً تهران"
              aria-invalid={!!errors.origin}
              className="border-border bg-surface h-11 rounded-md border px-3 font-normal"
            />
            {errors.origin ? <span className="text-danger text-xs">{errors.origin}</span> : null}
          </label>
        ) : null}
        <label
          className={cn(
            "flex flex-col gap-1.5 text-sm font-medium",
            !needsOrigin && "md:col-span-2",
          )}
        >
          {service === "hotel" ? "شهر" : "مقصد"}
          <input
            value={destination}
            onChange={(e) => setDestination(e.target.value)}
            placeholder="مثلاً مشهد"
            aria-invalid={!!errors.destination}
            className="border-border bg-surface h-11 rounded-md border px-3 font-normal"
          />
          {errors.destination ? (
            <span className="text-danger text-xs">{errors.destination}</span>
          ) : null}
        </label>
        <JalaliDatePicker
          label={service === "hotel" ? "تاریخ ورود" : "تاریخ رفت"}
          value={date}
          onChange={setDate}
          minISO={todayISO}
          error={errors.date}
        />
        <label className="flex flex-col gap-1.5 text-sm font-medium">
          {service === "hotel" ? "مهمان" : "مسافر"}
          <input
            type="number"
            min={1}
            max={9}
            value={passengers}
            onChange={(e) => setPassengers(Math.min(9, Math.max(1, Number(e.target.value) || 1)))}
            className="border-border bg-surface h-11 rounded-md border px-3 font-normal"
          />
        </label>
        <Button type="submit" size="lg" className="md:mt-[1.6rem]">
          <Search className="size-4" />
          جستجو
        </Button>
      </div>
    </form>
  );
}
