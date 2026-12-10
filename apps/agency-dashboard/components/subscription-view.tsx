"use client";

import {
  formatJalaliDate,
  formatJalaliDateTime,
  formatMoney,
  toPersianDigits,
} from "@travelnet/shared";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  INVOICE_STATUS,
  SUBSCRIPTION_STATUS,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { Suspense, useRef } from "react";
import { LIMIT_LABELS, periodLabel, usagePercent, usageText } from "@/lib/phase7";
import type { Invoice, InvoicePay, Page, Plan, SubscriptionSummary } from "@/lib/types";

type Tenant = "agency" | "supplier";

function ReturnNotice({ summary }: { summary: SubscriptionSummary | undefined }) {
  const back = useSearchParams().get("payment");
  if (!back || !summary) return null;
  const done = summary.open_invoices.length === 0;
  return (
    <div
      role="status"
      className={`rounded-md border px-4 py-3 text-sm ${
        done ? "border-success/40 bg-success/10" : "border-primary/40 bg-primary/10"
      }`}
    >
      {done
        ? "پرداخت تأیید شد و اشتراک شما به‌روز شد."
        : "نتیجه پرداخت هنوز تأیید نشده یا پرداخت ناموفق بود. صورت‌حساب همچنان باز است."}
    </div>
  );
}

export function SubscriptionView({ tenant }: { tenant: Tenant }) {
  const base = tenant === "agency" ? "/agencies/current" : "/suppliers/current";
  const opts = tenant === "agency" ? { agency: true } : { supplier: true };
  const qc = useQueryClient();
  const summary = useQuery({
    queryKey: ["subscription", tenant],
    queryFn: () => api<SubscriptionSummary>(`${base}/subscription`, opts),
  });
  const plans = useQuery({
    queryKey: ["plans", tenant],
    queryFn: () => api<Plan[]>(`/subscription-plans?audience=${tenant}`),
  });
  const invoices = useQuery({
    queryKey: ["subscription", tenant, "invoices"],
    queryFn: () => api<Page<Invoice>>(`${base}/subscription/invoices?page_size=50`, opts),
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["subscription", tenant] });

  const subscribe = useMutation({
    mutationFn: (planId: string) =>
      api<SubscriptionSummary>(`${base}/subscription`, {
        method: "POST",
        body: { plan_id: planId },
        ...opts,
      }),
    onSuccess: refresh,
  });
  const cancel = useMutation({
    mutationFn: (resume: boolean) =>
      api<SubscriptionSummary>(`${base}/subscription/cancel?resume=${resume}`, {
        method: "POST",
        ...opts,
      }),
    onSuccess: refresh,
  });
  // One idempotency key per invoice+method, so a double click never opens two checkouts.
  const keys = useRef(new Map<string, string>());
  const pay = useMutation({
    mutationFn: ({ id, method }: { id: string; method: "wallet" | "gateway" }) => {
      const k = `${id}:${method}`;
      if (!keys.current.has(k)) keys.current.set(k, crypto.randomUUID());
      return api<InvoicePay>(`${base}/subscription/invoices/${id}/pay`, {
        method: "POST",
        body: { method },
        idempotencyKey: keys.current.get(k),
        ...opts,
      });
    },
    onSuccess: (r) => {
      if (r.redirect_url) window.location.assign(r.redirect_url);
      else refresh();
    },
  });

  const s = summary.data;
  const sub = s?.subscription;
  const st = sub ? SUBSCRIPTION_STATUS[sub.status] : undefined;
  const live = sub && ["trialing", "incomplete", "active", "past_due"].includes(sub.status);
  const err = subscribe.error ?? cancel.error ?? pay.error;

  return (
    <div className="flex flex-col gap-6">
      <Suspense fallback={null}>
        <ReturnNotice summary={s} />
      </Suspense>
      {err ? <ErrorState message={errorMessage(err)} /> : null}

      <Card>
        <CardHeader
          title="اشتراک فعلی"
          description={
            s?.enforcement
              ? "برای استفاده از امکانات پنل، اشتراک فعال لازم است."
              : "اشتراک فعلاً اختیاری است؛ سقف‌های طرح فقط برای مشترکان اعمال می‌شود."
          }
        />
        <CardBody>
          {summary.isPending ? (
            <Skeleton className="h-24" />
          ) : summary.error ? (
            <ErrorState message={errorMessage(summary.error)} onRetry={() => summary.refetch()} />
          ) : !sub ? (
            <EmptyState title="هنوز طرحی انتخاب نکرده‌اید" />
          ) : (
            <div className="flex flex-col gap-4">
              <div className="flex flex-wrap items-center gap-3">
                <span className="text-lg font-bold">{s?.plan?.name_fa}</span>
                {st ? <Badge tone={st.tone}>{st.label}</Badge> : null}
                {sub.cancel_at_period_end && live ? (
                  <Badge tone="warning">در پایان دوره لغو می‌شود</Badge>
                ) : null}
              </div>
              <dl className="grid gap-3 text-sm sm:grid-cols-3">
                <div>
                  <dt className="text-fg-muted">شروع دوره</dt>
                  <dd>{formatJalaliDate(sub.current_period_start)}</dd>
                </div>
                <div>
                  <dt className="text-fg-muted">
                    {sub.status === "trialing" ? "پایان دوره آزمایشی" : "پایان دوره"}
                  </dt>
                  <dd>{formatJalaliDate(sub.current_period_end)}</dd>
                </div>
                {sub.ended_at ? (
                  <div>
                    <dt className="text-fg-muted">پایان اشتراک</dt>
                    <dd>{formatJalaliDate(sub.ended_at)}</dd>
                  </div>
                ) : null}
              </dl>
              {live && sub.status !== "incomplete" ? (
                <div>
                  <Button
                    variant="secondary"
                    loading={cancel.isPending}
                    onClick={() => cancel.mutate(sub.cancel_at_period_end)}
                  >
                    {sub.cancel_at_period_end ? "ادامه اشتراک" : "لغو در پایان دوره"}
                  </Button>
                </div>
              ) : null}
              {sub.status === "incomplete" ? (
                <div>
                  <Button
                    variant="secondary"
                    loading={cancel.isPending}
                    onClick={() => cancel.mutate(false)}
                  >
                    انصراف از این طرح
                  </Button>
                </div>
              ) : null}
            </div>
          )}
        </CardBody>
      </Card>

      {s ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader title="مصرف و سقف طرح" />
            <CardBody>
              <ul className="flex flex-col gap-3 text-sm">
                {s.usage.map((u) => {
                  const pct = usagePercent(u.used, u.limit);
                  return (
                    <li key={u.key}>
                      <div className="flex justify-between">
                        <span>{u.label_fa}</span>
                        <span className="text-fg-muted">{usageText(u.used, u.limit)}</span>
                      </div>
                      {pct !== null ? (
                        <div className="bg-surface-muted mt-1 h-1.5 rounded-full" aria-hidden>
                          <div
                            className={`h-1.5 rounded-full ${pct >= 100 ? "bg-danger" : "bg-primary"}`}
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="صورت‌حساب‌های پرداخت‌نشده"
              description="اشتراک فقط پس از تأیید پرداخت توسط سرور فعال یا تمدید می‌شود."
            />
            {s.open_invoices.length === 0 ? (
              <EmptyState title="صورت‌حساب بازی ندارید" />
            ) : (
              <ul className="divide-border divide-y text-sm">
                {s.open_invoices.map((inv) => (
                  <li key={inv.id} className="flex flex-col gap-2 px-5 py-3">
                    <div className="flex flex-wrap justify-between gap-2">
                      <span>
                        <span className="ltr inline-block font-medium">{inv.number}</span> ·{" "}
                        {inv.plan_name_fa}
                        <span className="text-fg-muted block text-xs">
                          دوره {formatJalaliDate(inv.period_start)} تا{" "}
                          {formatJalaliDate(inv.period_end)} · سررسید {formatJalaliDate(inv.due_at)}
                        </span>
                      </span>
                      <span className="font-medium">
                        {formatMoney({ amount: inv.total, currency: inv.currency })}
                        {inv.tax_amount > 0 ? (
                          <span className="text-fg-muted block text-xs font-normal">
                            شامل {formatMoney({ amount: inv.tax_amount, currency: inv.currency })}{" "}
                            مالیات بر ارزش افزوده
                          </span>
                        ) : null}
                      </span>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {tenant === "agency" ? (
                        <Button
                          size="sm"
                          loading={pay.isPending && pay.variables?.id === inv.id}
                          onClick={() => pay.mutate({ id: inv.id, method: "wallet" })}
                        >
                          پرداخت از کیف پول
                        </Button>
                      ) : null}
                      <Button
                        size="sm"
                        variant={tenant === "agency" ? "secondary" : "primary"}
                        loading={pay.isPending && pay.variables?.id === inv.id}
                        onClick={() => pay.mutate({ id: inv.id, method: "gateway" })}
                      >
                        پرداخت آنلاین
                      </Button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      ) : null}

      <Card>
        <CardHeader
          title="طرح‌های اشتراک"
          description="تغییر طرح از همین لحظه اعمال می‌شود و مانده دوره قبلی محاسبه و برگشت داده نمی‌شود."
        />
        <CardBody>
          {plans.isPending ? (
            <Skeleton className="h-32" />
          ) : plans.error ? (
            <ErrorState message={errorMessage(plans.error)} />
          ) : plans.data.length === 0 ? (
            <EmptyState title="هنوز طرحی توسط تراول‌نت منتشر نشده است" />
          ) : (
            <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {plans.data.map((p) => {
                const current = live && sub?.plan_id === p.id && sub.status !== "incomplete";
                return (
                  <li
                    key={p.id}
                    className="border-border flex flex-col gap-3 rounded-lg border p-4"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold">{p.name_fa}</span>
                      {current ? <Badge tone="success">طرح فعلی</Badge> : null}
                    </div>
                    <div className="text-lg font-bold">
                      {p.price_amount === 0
                        ? "رایگان"
                        : formatMoney({ amount: p.price_amount, currency: p.currency })}
                      <span className="text-fg-muted text-sm font-normal">
                        {" "}
                        / {periodLabel(p.period_months)}
                      </span>
                    </div>
                    {p.description_fa ? (
                      <p className="text-fg-muted text-sm">{p.description_fa}</p>
                    ) : null}
                    <ul className="text-sm">
                      {Object.keys(LIMIT_LABELS)
                        .filter((k) => s?.usage.some((u) => u.key === k))
                        .map((k) => (
                          <li key={k}>
                            {LIMIT_LABELS[k]}:{" "}
                            {p.limits[k] === undefined ? "نامحدود" : toPersianDigits(p.limits[k])}
                          </li>
                        ))}
                    </ul>
                    {p.trial_days > 0 ? (
                      <p className="text-success text-xs">دوره آزمایشی رایگان برای اولین اشتراک</p>
                    ) : null}
                    <div className="mt-auto">
                      <Button
                        size="sm"
                        disabled={!!current}
                        loading={subscribe.isPending && subscribe.variables === p.id}
                        onClick={() => subscribe.mutate(p.id)}
                      >
                        {live ? "تغییر به این طرح" : "انتخاب طرح"}
                      </Button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="سوابق صورت‌حساب" />
        {invoices.isPending ? (
          <Skeleton className="m-5 h-24" />
        ) : invoices.error ? (
          <div className="p-5">
            <ErrorState message={errorMessage(invoices.error)} />
          </div>
        ) : invoices.data.items.length === 0 ? (
          <EmptyState title="صورت‌حسابی صادر نشده است" />
        ) : (
          <ul className="divide-border divide-y text-sm">
            {invoices.data.items.map((inv) => {
              const b = INVOICE_STATUS[inv.status];
              return (
                <li
                  key={inv.id}
                  className="flex flex-wrap items-center justify-between gap-2 px-5 py-3"
                >
                  <span>
                    <span className="ltr inline-block font-medium">{inv.number}</span> ·{" "}
                    {inv.plan_name_fa}
                    <span className="text-fg-muted block text-xs">
                      صدور {formatJalaliDateTime(inv.issued_at)}
                      {inv.paid_at ? ` · پرداخت ${formatJalaliDateTime(inv.paid_at)}` : ""}
                    </span>
                  </span>
                  <span className="flex items-center gap-2">
                    {formatMoney({ amount: inv.total, currency: inv.currency })}
                    <Badge tone={b?.tone ?? "neutral"}>{b?.label ?? inv.status}</Badge>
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
