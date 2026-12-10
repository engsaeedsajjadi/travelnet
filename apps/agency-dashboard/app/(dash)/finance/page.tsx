"use client";

import { formatJalaliDateTime, formatMoney } from "@travelnet/shared";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  Field,
  GATEWAY_PAYMENT_STATUS,
  LEDGER_KIND,
  SandboxNotice,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useRef, useState, type FormEvent } from "react";
import { parseTopupToman, paymentResult, signedMoney } from "@/lib/finance";
import type { Page, Payment, PaymentStart, StatementLine, Wallet } from "@/lib/types";

const TONE_CLASS = {
  success: "border-success/40 bg-success/10",
  danger: "border-danger/40 bg-danger/10",
  info: "border-primary/40 bg-primary/10",
} as const;

function PaymentReturn({ payments }: { payments: Payment[] | undefined }) {
  const id = useSearchParams().get("payment");
  if (!id || !payments) return null;
  const p = payments.find((x) => x.id === id);
  const r = paymentResult(p?.status);
  return (
    <div role="status" className={`rounded-md border px-4 py-3 text-sm ${TONE_CLASS[r.tone]}`}>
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

export default function AgencyFinancePage() {
  const wallet = useQuery({
    queryKey: ["finance", "wallet"],
    queryFn: () => api<Wallet>("/agencies/current/wallet", { agency: true }),
  });
  const lines = useQuery({
    queryKey: ["finance", "lines"],
    queryFn: () =>
      api<Page<StatementLine>>("/agencies/current/wallet/transactions?page_size=50", {
        agency: true,
      }),
  });
  const payments = useQuery({
    queryKey: ["finance", "payments"],
    queryFn: () => api<Page<Payment>>("/agencies/current/payments?page_size=50", { agency: true }),
  });

  const [amount, setAmount] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  // Retrying the same amount reuses the key, so a double click never opens two payments.
  const attempt = useRef<{ rial: number; key: string } | null>(null);
  const topup = useMutation({
    mutationFn: ({ rial, key }: { rial: number; key: string }) =>
      api<PaymentStart>("/agencies/current/wallet/topups", {
        method: "POST",
        body: { amount: rial },
        agency: true,
        idempotencyKey: key,
      }),
    onSuccess: (r) => {
      if (r.redirect_url) window.location.assign(r.redirect_url);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const parsed = parseTopupToman(amount);
    if ("error" in parsed) {
      setFormError(parsed.error);
      return;
    }
    setFormError(null);
    if (attempt.current?.rial !== parsed.rial)
      attempt.current = { rial: parsed.rial, key: crypto.randomUUID() };
    topup.mutate(attempt.current);
  };

  const w = wallet.data;
  return (
    <div className="flex flex-col gap-6">
      <Suspense fallback={null}>
        <PaymentReturn payments={payments.data?.items} />
      </Suspense>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader
            title="کیف پول آژانس"
            description="پرداخت رزروها از کیف پول فوری انجام می‌شود. کمیسیون همکاری و وجه رزروهای لغوشده نیز به همین کیف پول برمی‌گردد."
          />
          <CardBody>
            {wallet.isPending ? (
              <Skeleton className="h-24" />
            ) : wallet.error ? (
              <ErrorState message={errorMessage(wallet.error)} onRetry={() => wallet.refetch()} />
            ) : w ? (
              <div className="flex flex-col gap-4">
                <dl className="grid gap-4 text-sm sm:grid-cols-3">
                  <div>
                    <dt className="text-fg-muted">موجودی</dt>
                    <dd className={`text-lg font-bold ${w.balance < 0 ? "text-danger" : ""}`}>
                      {formatMoney({ amount: w.balance, currency: w.currency })}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-fg-muted">سقف اعتبار</dt>
                    <dd>{formatMoney({ amount: w.credit_limit, currency: w.currency })}</dd>
                  </div>
                  <div>
                    <dt className="text-fg-muted">قابل استفاده</dt>
                    <dd className="font-medium">
                      {formatMoney({ amount: w.available, currency: w.currency })}
                    </dd>
                  </div>
                </dl>
                {w.is_sandbox ? (
                  <SandboxNotice>
                    درگاه پرداخت در حالت آزمایشی است؛ هیچ پول واقعی جابه‌جا نمی‌شود.
                  </SandboxNotice>
                ) : null}
              </div>
            ) : null}
          </CardBody>
        </Card>

        <Card>
          <CardHeader
            title="شارژ کیف پول"
            description="به درگاه پرداخت منتقل می‌شوید. موجودی فقط پس از تأیید پرداخت توسط سرور افزایش می‌یابد."
          />
          <CardBody>
            <form onSubmit={submit} className="flex flex-col gap-3">
              <Field
                label="مبلغ (تومان)"
                inputMode="numeric"
                ltr
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
                error={formError ?? undefined}
              />
              <div>
                <Button type="submit" loading={topup.isPending}>
                  پرداخت و شارژ
                </Button>
              </div>
              {topup.error ? <ErrorState message={errorMessage(topup.error)} /> : null}
            </form>
          </CardBody>
        </Card>
      </div>

      <Card>
        <CardHeader title="گردش کیف پول" />
        {lines.isPending ? (
          <Skeleton className="m-5 h-32" />
        ) : lines.error ? (
          <div className="p-5">
            <ErrorState message={errorMessage(lines.error)} onRetry={() => lines.refetch()} />
          </div>
        ) : lines.data.items.length === 0 ? (
          <EmptyState title="هنوز تراکنشی ثبت نشده است" />
        ) : (
          <ul className="divide-border divide-y text-sm">
            {lines.data.items.map((l) => (
              <li
                key={l.id}
                className="flex flex-wrap items-center justify-between gap-2 px-5 py-3"
              >
                <span>
                  <span className="font-medium">{LEDGER_KIND[l.kind] ?? l.kind}</span>
                  <span className="text-fg-muted block text-xs">
                    {l.memo} · {formatJalaliDateTime(l.created_at)} ·{" "}
                    <span className="ltr inline-block">{l.entry_reference}</span>
                    {l.booking_id ? (
                      <>
                        {" · "}
                        <Link className="text-primary underline" href={`/bookings/${l.booking_id}`}>
                          رزرو
                        </Link>
                      </>
                    ) : null}
                  </span>
                </span>
                <span
                  className={`ltr inline-block font-medium ${l.amount < 0 ? "text-danger" : "text-success"}`}
                >
                  {signedMoney(l.amount, l.currency)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card>
        <CardHeader title="پرداخت‌های آنلاین" />
        {payments.isPending ? (
          <Skeleton className="m-5 h-24" />
        ) : payments.error ? (
          <div className="p-5">
            <ErrorState message={errorMessage(payments.error)} />
          </div>
        ) : payments.data.items.length === 0 ? (
          <EmptyState title="پرداخت آنلاینی ثبت نشده است" />
        ) : (
          <ul className="divide-border divide-y text-sm">
            {payments.data.items.map((p) => {
              const s = GATEWAY_PAYMENT_STATUS[p.status];
              return (
                <li
                  key={p.id}
                  className="flex flex-wrap items-center justify-between gap-2 px-5 py-3"
                >
                  <span>
                    <span className="ltr inline-block font-medium">{p.reference}</span> ·{" "}
                    {p.purpose === "wallet_topup" ? "شارژ کیف پول" : "پرداخت رزرو"}
                    <span className="text-fg-muted block text-xs">
                      {formatJalaliDateTime(p.created_at)}
                      {p.is_sandbox ? " · آزمایشی" : ""}
                    </span>
                  </span>
                  <span className="flex items-center gap-2">
                    {formatMoney({ amount: p.amount, currency: p.currency })}
                    <Badge tone={s?.tone ?? "neutral"}>{s?.label ?? p.status}</Badge>
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </Card>
    </div>
  );
}
