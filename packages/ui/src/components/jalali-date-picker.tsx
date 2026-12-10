"use client";

import {
  JALALI_MONTHS,
  jalaliMonthLength,
  jalaliToGregorianISO,
  toJalaliParts,
  toPersianDigits,
} from "@travelnet/shared";
import { CalendarDays, ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { cn } from "../cn";

const WEEKDAYS = ["ش", "ی", "د", "س", "چ", "پ", "ج"]; // Saturday-first Iranian week

function weekdayIndexSatFirst(iso: string): number {
  // JS getUTCDay: 0=Sun..6=Sat -> Saturday-first index
  return (new Date(`${iso}T12:00:00Z`).getUTCDay() + 1) % 7;
}

export interface JalaliDatePickerProps {
  label: string;
  /** Gregorian ISO date (YYYY-MM-DD) — what the API receives. */
  value: string | null;
  onChange: (iso: string) => void;
  minISO?: string;
  error?: string;
}

/** Jalali calendar UI; stores/emits Gregorian ISO dates for API interoperability. */
export function JalaliDatePicker({ label, value, onChange, minISO, error }: JalaliDatePickerProps) {
  const id = useId();
  const today = toJalaliParts(new Date());
  const initial = value ? toJalaliParts(new Date(`${value}T12:00:00Z`)) : today;
  const [view, setView] = useState({ year: initial.year, month: initial.month });
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const shift = (delta: number) =>
    setView((v) => {
      const idx = v.year * 12 + (v.month - 1) + delta;
      return { year: Math.floor(idx / 12), month: (idx % 12) + 1 };
    });

  const len = jalaliMonthLength(view.year, view.month);
  const firstISO = jalaliToGregorianISO(view.year, view.month, 1);
  const lead = weekdayIndexSatFirst(firstISO);
  const selected = value ? toJalaliParts(new Date(`${value}T12:00:00Z`)) : null;
  const display = selected
    ? `${toPersianDigits(selected.day)} ${JALALI_MONTHS[selected.month - 1]} ${toPersianDigits(selected.year)}`
    : "انتخاب تاریخ";

  return (
    <div className="relative flex flex-col gap-1.5" ref={ref}>
      <span id={`${id}-label`} className="text-fg text-sm font-medium">
        {label}
      </span>
      <button
        type="button"
        aria-labelledby={`${id}-label`}
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        className={cn(
          "border-border bg-surface flex h-11 items-center justify-between rounded-md border px-3 text-sm",
          !selected && "text-fg-muted",
          error && "border-danger",
        )}
      >
        {display}
        <CalendarDays className="text-fg-muted size-4" aria-hidden />
      </button>
      {error ? <p className="text-danger text-xs">{error}</p> : null}
      {open ? (
        <div
          role="dialog"
          aria-label={label}
          className="border-border bg-surface shadow-float absolute top-full z-50 mt-2 w-72 rounded-lg border p-3"
        >
          <div className="mb-2 flex items-center justify-between">
            <button
              type="button"
              aria-label="ماه قبل"
              onClick={() => shift(-1)}
              className="hover:bg-surface-muted rounded p-1"
            >
              <ChevronRight className="size-4" />
            </button>
            <span className="text-sm font-bold">
              {JALALI_MONTHS[view.month - 1]} {toPersianDigits(view.year)}
            </span>
            <button
              type="button"
              aria-label="ماه بعد"
              onClick={() => shift(1)}
              className="hover:bg-surface-muted rounded p-1"
            >
              <ChevronLeft className="size-4" />
            </button>
          </div>
          <div className="grid grid-cols-7 gap-1 text-center text-xs" role="grid">
            {WEEKDAYS.map((w) => (
              <span key={w} className="text-fg-muted py-1" role="columnheader">
                {w}
              </span>
            ))}
            {Array.from({ length: lead }, (_, i) => (
              <span key={`pad-${i}`} />
            ))}
            {Array.from({ length: len }, (_, i) => {
              const day = i + 1;
              const iso = jalaliToGregorianISO(view.year, view.month, day);
              const disabled = minISO !== undefined && iso < minISO;
              const isSel =
                selected?.year === view.year &&
                selected.month === view.month &&
                selected.day === day;
              return (
                <button
                  key={day}
                  type="button"
                  role="gridcell"
                  disabled={disabled}
                  aria-selected={isSel}
                  aria-label={`${toPersianDigits(day)} ${JALALI_MONTHS[view.month - 1]}`}
                  onClick={() => {
                    onChange(iso);
                    setOpen(false);
                  }}
                  className={cn(
                    "hover:bg-surface-muted rounded-md py-1.5 transition-colors disabled:opacity-30",
                    isSel && "bg-primary text-primary-fg hover:bg-primary",
                  )}
                >
                  {toPersianDigits(day)}
                </button>
              );
            })}
          </div>
        </div>
      ) : null}
    </div>
  );
}
