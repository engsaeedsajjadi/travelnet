"use client";

import type { Schemas } from "@travelnet/contracts";
import {
  formatJalaliDate,
  formatJalaliDateTime,
  formatMoney,
  PAX_LABELS,
  paymentResult,
  toPersianDigits,
  type PaxType,
} from "@travelnet/shared";
import {
  Badge,
  BOOKING_STATUS,
  Button,
  Card,
  CardBody,
  CardHeader,
  ErrorState,
  Field,
  PAYMENT_STATUS,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage, OpenDispute } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useSearchParams } from "next/navigation";
import { Suspense, useRef, useState } from "react";
import { AccountShell } from "@/components/account-shell";

type Booking = Schemas["BookingOut"];
type Payment = Schemas["PaymentOut"];
type Quote = Schemas["CancellationQuoteOut"];

const TONE = {
  success: "border-success/40 bg-success/10",
  danger: "border-danger/40 bg-danger/10",
  info: "border-primary/40 bg-primary/10",
} as const;

function PaymentReturn({ bookingId }: { bookingId: string }) {
  const id = useSearchParams().get("payment");
  const payments = useQuery({
    queryKey: ["my-payments"],
    queryFn: () => api<{ items: Payment[] }>("/me/payments?page_size=50"),
    enabled: !!id,
  });
  if (!id || !payments.data) return null;
  const p = payments.data.items.find((x) => x.id === id && x.booking_id === bookingId);
  const r = paymentResult(p?.status);
  return (
    <div role="status" className={`rounded-md border px-4 py-3 text-sm ${TONE[r.tone]}`}>
      {r.text}
      {p?.tracking_code ? (
        <span className="text-fg-muted">
          {" "}
          کد پیگیری: <span className="ltr inline-block">{p.tracking_code}</span>
        </span>
      ) : null}
    </div>
  );
}

function Detail() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  const key = ["my-booking", id];
  const q = useQuery({
    queryKey: key,
    queryFn: () => api<Booking>(`/me/bookings/${id}`),
    refetchInterval: 30_000,
  });
  const payKey = useRef<string | null>(null);
  const pay = useMutation({
    mutationFn: () => {
      payKey.current ??= crypto.randomUUID();
      return api<{ redirect_url: string }>(`/me/bookings/${id}/pay`, {
        method: "POST",
        idempotencyKey: payKey.current,
      });
    },
    onSuccess: (r) => window.location.assign(r.redirect_url),
  });
  const [quote, setQuote] = useState<Quote | null>(null);
  const [reason, setReason] = useState("");
  const getQuote = useMutation({
    mutationFn: () => api<Quote>(`/me/bookings/${id}/cancellation-quote`),
    onSuccess: setQuote,
  });
  const cancel = useMutation({
    mutationFn: (version: number) =>
      api<Booking>(`/me/bookings/${id}/cancel`, {
        method: "POST",
        body: { reason: reason || null, version },
      }),
    onSuccess: (b) => {
      setQuote(null);
      qc.setQueryData(key, b);
      void qc.invalidateQueries({ queryKey: ["my-bookings"] });
    },
  });

  if (q.isPending) return <Skeleton className="h-60" />;
  if (q.error) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />;
  const b = q.data;
  const st = BOOKING_STATUS[b.status];
  const ps = PAYMENT_STATUS[b.payment_status];
  const open = b.status === "pending_supplier" || b.status === "confirmed";
  const payable = open && b.payment_status === "unpaid" && b.total_amount > 0;
  const disputable =
    (b.status === "confirmed" || b.status === "cancelled") && b.paid_amount > b.refunded_amount;

  return (
    <div className="flex flex-col gap-6">
      <Suspense fallback={null}>
        <PaymentReturn bookingId={b.id} />
      </Suspense>
      <Link href="/account/bookings" className="text-primary text-sm underline">
        بازگشت به رزروهای من
      </Link>
      <Card>
        <CardHeader
          title={b.items[0]?.title ?? "رزرو"}
          description={`${b.supplier.name_fa} · ثبت ${formatJalaliDateTime(b.created_at)}`}
        />
        <CardBody className="flex flex-col gap-4 text-sm">
          <div className="flex flex-wrap items-center gap-2">
            <span className="ltr inline-block font-medium">{b.reference}</span>
            {st ? <Badge tone={st.tone}>{st.label}</Badge> : null}
            {ps ? <Badge tone={ps.tone}>{ps.label}</Badge> : null}
          </div>
          {b.status === "pending_supplier" ? (
            <p className="text-fg-muted">
              رزرو شما ثبت شده و منتظر تأیید تأمین‌کننده است
              {b.hold_expires_at ? ` (تا ${formatJalaliDateTime(b.hold_expires_at)})` : ""}. تا
              تأیید، این رزرو قطعی نیست.
            </p>
          ) : null}
          {b.status_reason ? <p className="text-fg-muted">علت: {b.status_reason}</p> : null}
          <dl className="grid gap-3 sm:grid-cols-3">
            <div>
              <dt className="text-fg-muted">مبلغ کل</dt>
              <dd className="font-bold">
                {formatMoney({ amount: b.total_amount, currency: b.currency })}
              </dd>
            </div>
            {b.paid_amount > 0 ? (
              <div>
                <dt className="text-fg-muted">پرداخت شده</dt>
                <dd>{formatMoney({ amount: b.paid_amount, currency: b.currency })}</dd>
              </div>
            ) : null}
            {b.refunded_amount > 0 ? (
              <div>
                <dt className="text-fg-muted">بازگشت داده شده</dt>
                <dd>{formatMoney({ amount: b.refunded_amount, currency: b.currency })}</dd>
              </div>
            ) : null}
            {b.supplier_reference ? (
              <div>
                <dt className="text-fg-muted">شماره تأیید تأمین‌کننده</dt>
                <dd className="ltr text-start">{b.supplier_reference}</dd>
              </div>
            ) : null}
          </dl>
          <ul className="flex flex-col gap-1">
            {b.items.map((it) => (
              <li key={it.id}>
                {it.title} · {formatJalaliDate(it.service_date)}
                {it.units ? ` · ${toPersianDigits(it.units)} واحد` : ""}
              </li>
            ))}
          </ul>
          <div>
            <p className="mb-1 font-medium">مسافران</p>
            <ul className="text-fg-muted flex flex-col gap-1">
              {b.passengers.map((p) => (
                <li key={p.id}>
                  {p.first_name} {p.last_name} ({PAX_LABELS[p.pax_type as PaxType] ?? p.pax_type}) ·
                  مدرک <span className="ltr inline-block">***{p.document_last4}</span>
                </li>
              ))}
            </ul>
          </div>
        </CardBody>
      </Card>

      {payable || open || disputable ? (
        <Card>
          <CardHeader title="اقدامات" />
          <CardBody className="flex flex-col gap-4">
            {payable ? (
              <div className="flex flex-col gap-2">
                <div>
                  <Button loading={pay.isPending} onClick={() => pay.mutate()}>
                    پرداخت آنلاین {formatMoney({ amount: b.total_amount, currency: b.currency })}
                  </Button>
                </div>
                <p className="text-fg-muted text-xs">
                  به درگاه پرداخت منتقل می‌شوید. پرداخت فقط پس از تأیید سرور ثبت می‌شود و به‌تنهایی
                  رزرو را قطعی نمی‌کند.
                </p>
                {pay.error ? <ErrorState message={errorMessage(pay.error)} /> : null}
              </div>
            ) : null}
            {open ? (
              quote ? (
                <div className="border-warning/40 bg-warning/10 flex flex-col gap-3 rounded-md border p-4 text-sm">
                  <p>
                    جریمه لغو:{" "}
                    <strong>
                      {formatMoney({ amount: quote.penalty, currency: quote.currency })}
                    </strong>
                    {" — "}مبلغ قابل استرداد:{" "}
                    <strong>
                      {formatMoney({ amount: quote.refund_due, currency: quote.currency })}
                    </strong>
                    . بازپرداخت به همان کارتی انجام می‌شود که با آن پرداخت کرده‌اید.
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
              )
            ) : null}
            {getQuote.error || cancel.error ? (
              <ErrorState message={errorMessage(getQuote.error ?? cancel.error)} />
            ) : null}
            {disputable ? <OpenDispute booking={b} tenant="customer" /> : null}
          </CardBody>
        </Card>
      ) : null}
    </div>
  );
}

export default function MyBookingPage() {
  return (
    <AccountShell>
      <Detail />
    </AccountShell>
  );
}
