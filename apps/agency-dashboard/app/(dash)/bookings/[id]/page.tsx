"use client";

import { formatMoney } from "@travelnet/shared";
import { Button, ErrorState, Field } from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useRef, useState } from "react";
import { BookingDetail, BookingLoading } from "@/components/booking-view";
import { OpenDispute } from "@travelnet/ui/app";
import { paymentResult } from "@/lib/finance";
import type { Booking, CancellationQuote, Page, Payment, PayResult } from "@/lib/types";

/** Shown when the payer comes back from the gateway (?payment=<id>). */
function PaymentReturn() {
  const id = useSearchParams().get("payment");
  const payments = useQuery({
    queryKey: ["finance", "payments"],
    queryFn: () => api<Page<Payment>>("/agencies/current/payments?page_size=50", { agency: true }),
    enabled: !!id,
  });
  if (!id || !payments.data) return null;
  const r = paymentResult(payments.data.items.find((p) => p.id === id)?.status);
  const cls =
    r.tone === "success"
      ? "border-success/40 bg-success/10"
      : r.tone === "danger"
        ? "border-danger/40 bg-danger/10"
        : "border-primary/40 bg-primary/10";
  return (
    <div role="status" className={`mb-4 rounded-md border px-4 py-3 text-sm ${cls}`}>
      {r.text}
    </div>
  );
}

/** Pay an unpaid booking from the wallet or online. Paying does not confirm a booking. */
function PayActions({ booking, onPaid }: { booking: Booking; onPaid: (b: Booking) => void }) {
  // one key per (booking, method): a retry never charges twice
  const keys = useRef<Record<string, string>>({});
  const pay = useMutation({
    mutationFn: (method: "wallet" | "gateway") => {
      keys.current[method] ??= crypto.randomUUID();
      return api<PayResult>(`/agencies/current/bookings/${booking.id}/pay`, {
        method: "POST",
        body: { method },
        agency: true,
        idempotencyKey: keys.current[method],
      });
    },
    onSuccess: (r) => {
      if (r.booking) onPaid(r.booking);
      else if (r.redirect_url) window.location.assign(r.redirect_url);
    },
  });
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm">
        این رزرو هنوز پرداخت نشده است
        {booking.status === "pending_supplier"
          ? "؛ پرداخت آن را قطعی نمی‌کند و تا تأیید تأمین‌کننده نزد تراول‌نت امانت می‌ماند. در صورت رد یا انقضا، وجه به کیف پول برمی‌گردد."
          : "."}
      </p>
      <div className="flex flex-wrap gap-2">
        <Button
          loading={pay.isPending && pay.variables === "wallet"}
          onClick={() => pay.mutate("wallet")}
        >
          پرداخت از کیف پول
        </Button>
        <Button
          variant="outline"
          loading={pay.isPending && pay.variables === "gateway"}
          onClick={() => pay.mutate("gateway")}
        >
          پرداخت آنلاین
        </Button>
      </div>
      {pay.error ? <ErrorState message={errorMessage(pay.error)} /> : null}
    </div>
  );
}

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
  const payable = cancellable && b.payment_status === "unpaid" && b.total_amount > 0;
  const disputable =
    (b.status === "confirmed" || b.status === "cancelled") && b.paid_amount > b.refunded_amount;

  return (
    <>
      <Suspense fallback={null}>
        <PaymentReturn />
      </Suspense>
      <BookingDetail
        booking={b}
        scope="agency"
        documentBase={base}
        actions={
          <div className="flex flex-col gap-4">
            {cancellable ? (
              <div className="flex flex-col gap-4">
                {payable ? (
                  <PayActions
                    booking={b}
                    onPaid={(x) => {
                      qc.setQueryData(key, x);
                      void qc.invalidateQueries({ queryKey: ["finance"] });
                    }}
                  />
                ) : null}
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
            ) : null}
            {disputable ? <OpenDispute booking={b} tenant="agency" /> : null}
          </div>
        }
      />
    </>
  );
}
