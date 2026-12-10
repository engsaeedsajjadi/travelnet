"use client";

import { Button, ErrorState, Field } from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { BookingDetail, BookingLoading } from "@/components/booking-view";
import type { Booking } from "@/lib/types";

type Mode = "confirm" | "reject" | null;

export default function SupplierBookingPage() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  const base = `/suppliers/current/bookings/${id}`;
  const key = ["supplier", "booking", id];
  const booking = useQuery({
    queryKey: key,
    queryFn: () => api<Booking>(base, { supplier: true }),
    refetchInterval: 30_000,
  });
  const [mode, setMode] = useState<Mode>(null);
  const [ref, setRef] = useState("");
  const [text, setText] = useState("");
  const act = useMutation({
    mutationFn: ({ action, body }: { action: string; body: Record<string, unknown> }) =>
      api<Booking>(`${base}/${action}`, { method: "POST", body, supplier: true }),
    onSuccess: (b) => {
      setMode(null);
      qc.setQueryData(key, b);
      void qc.invalidateQueries({ queryKey: ["supplier", "bookings"] });
    },
  });

  if (!booking.data)
    return <BookingLoading error={booking.error} retry={() => booking.refetch()} />;
  const b = booking.data;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (mode === "confirm") {
      act.mutate({
        action: "confirm",
        body: { supplier_reference: ref.trim() || null, note: text.trim() || null },
      });
    } else if (mode === "reject") {
      act.mutate({ action: "reject", body: { reason: text.trim() } });
    }
  };

  return (
    <BookingDetail
      booking={b}
      scope="supplier"
      documentBase={base}
      actions={
        b.status === "pending_supplier" ? (
          <div className="flex flex-col gap-3">
            {mode ? (
              <form onSubmit={submit} className="flex flex-col gap-3">
                {mode === "confirm" ? (
                  <Field
                    label="کد رزرو در سیستم شما (اختیاری)"
                    ltr
                    value={ref}
                    onChange={(e) => setRef(e.target.value)}
                  />
                ) : null}
                <Field
                  label={mode === "reject" ? "علت رد (الزامی)" : "یادداشت (اختیاری)"}
                  value={text}
                  required={mode === "reject"}
                  minLength={mode === "reject" ? 3 : undefined}
                  onChange={(e) => setText(e.target.value)}
                />
                <div className="flex gap-2">
                  <Button
                    type="submit"
                    variant={mode === "reject" ? "danger" : "primary"}
                    loading={act.isPending}
                  >
                    {mode === "reject" ? "رد رزرو" : "تأیید قطعی رزرو"}
                  </Button>
                  <Button type="button" variant="ghost" onClick={() => setMode(null)}>
                    انصراف
                  </Button>
                </div>
              </form>
            ) : (
              <div className="flex gap-2">
                <Button onClick={() => setMode("confirm")}>تأیید رزرو</Button>
                <Button variant="outline" onClick={() => setMode("reject")}>
                  رد رزرو
                </Button>
              </div>
            )}
            {act.error ? <ErrorState message={errorMessage(act.error)} /> : null}
          </div>
        ) : null
      }
    />
  );
}
