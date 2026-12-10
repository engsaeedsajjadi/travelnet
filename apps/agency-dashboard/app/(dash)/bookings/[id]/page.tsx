"use client";

import { formatMoney } from "@travelnet/shared";
import { Button, ErrorState, Field } from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";
import { BookingDetail, BookingLoading } from "@/components/booking-view";
import type { Booking, CancellationQuote } from "@/lib/types";

export default function AgencyBookingPage() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  const base = `/agencies/current/bookings/${id}`;
  const key = ["booking", id];
  const booking = useQuery({
    queryKey: key,
    queryFn: () => api<Booking>(base, { agency: true }),
    refetchInterval: 30_000,
  });
  const [quote, setQuote] = useState<CancellationQuote | null>(null);
  const [reason, setReason] = useState("");
  const getQuote = useMutation({
    mutationFn: () => api<CancellationQuote>(`${base}/cancellation-quote`, { agency: true }),
    onSuccess: setQuote,
  });
  const cancel = useMutation({
    mutationFn: (version: number) =>
      api<Booking>(`${base}/cancel`, {
        method: "POST",
        body: { reason: reason || null, version },
        agency: true,
      }),
    onSuccess: (b) => {
      setQuote(null);
      qc.setQueryData(key, b);
      void qc.invalidateQueries({ queryKey: ["bookings"] });
    },
  });

  if (!booking.data)
    return <BookingLoading error={booking.error} retry={() => booking.refetch()} />;
  const b = booking.data;
  const cancellable = b.status === "pending_supplier" || b.status === "confirmed";

  return (
    <BookingDetail
      booking={b}
      scope="agency"
      documentBase={base}
      actions={
        cancellable ? (
          <div className="flex flex-col gap-3">
            {quote ? (
              <div className="border-warning/40 bg-warning/10 flex flex-col gap-3 rounded-md border p-4 text-sm">
                <p>
                  جریمه لغو بر اساس قوانین فعلی:{" "}
                  <strong>
                    {formatMoney({ amount: quote.penalty, currency: quote.currency })}
                  </strong>{" "}
                  — مبلغ قابل استرداد:{" "}
                  <strong>
                    {formatMoney({ amount: quote.refund_due, currency: quote.currency })}
                  </strong>
                  . این برآورد است و تسویه نهایی در بخش مالی انجام می‌شود.
                </p>
                <Field
                  label="علت لغو (اختیاری)"
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                />
                <div className="flex gap-2">
                  <Button
                    variant="danger"
                    loading={cancel.isPending}
                    onClick={() => cancel.mutate(b.version)}
                  >
                    تأیید لغو رزرو
                  </Button>
                  <Button variant="ghost" onClick={() => setQuote(null)}>
                    انصراف
                  </Button>
                </div>
              </div>
            ) : (
              <div>
                <Button
                  variant="outline"
                  loading={getQuote.isPending}
                  onClick={() => getQuote.mutate()}
                >
                  لغو رزرو…
                </Button>
              </div>
            )}
            {getQuote.error || cancel.error ? (
              <ErrorState message={errorMessage(getQuote.error ?? cancel.error)} />
            ) : null}
          </div>
        ) : null
      }
    />
  );
}
