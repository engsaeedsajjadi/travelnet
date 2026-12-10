"use client";

import { formatJalaliDate, formatJalaliDateTime, formatMoney } from "@travelnet/shared";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  Field,
  INVOICE_STATUS,
  PLAN_STATUS,
  Select,
  Skeleton,
  SUBSCRIPTION_STATUS,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { tomanToRial } from "@/lib/money";
import type { AdminSubscription, Invoice, Page, Plan } from "@/lib/types";

const LIMITS: Record<string, Array<{ key: string; label: string }>> = {
  agency: [
    { key: "members", label: "سقف کاربران" },
    { key: "branches", label: "سقف شعب" },
    { key: "monthly_bookings", label: "سقف رزرو در ماه (شمسی)" },
  ],
  supplier: [
    { key: "members", label: "سقف کاربران" },
    { key: "products", label: "سقف محصولات" },
  ],
};
const LIMIT_NAME: Record<string, string> = {
  members: "کاربران",
  branches: "شعب",
  monthly_bookings: "رزرو ماهانه",
  products: "محصولات",
};
const PERIODS = [
  { value: "1", label: "ماهانه" },
  { value: "3", label: "سه‌ماهه" },
  { value: "6", label: "شش‌ماهه" },
  { value: "12", label: "سالانه" },
];

function PlanForm() {
  const qc = useQueryClient();
  const [audience, setAudience] = useState("agency");
  const [formError, setFormError] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api<Plan>("/admin/subscriptions/plans", { method: "POST", body }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "plans"] }),
  });
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    const price = tomanToRial(String(f.get("price") ?? ""), true);
    if (price === null) {
      setFormError("قیمت را به عدد صحیح (تومان) وارد کنید؛ صفر یعنی رایگان.");
      return;
    }
    const limits: Record<string, number | null> = {};
    for (const l of LIMITS[audience] ?? []) {
      const v = String(f.get(`limit_${l.key}`) ?? "").trim();
      limits[l.key] = v === "" ? null : Number(v);
    }
    setFormError(null);
    create.mutate(
      {
        code: String(f.get("code") ?? "").trim(),
        audience,
        name_fa: f.get("name_fa"),
        description_fa: String(f.get("description_fa") ?? "").trim() || null,
        price_amount: price,
        period_months: Number(f.get("period_months")),
        trial_days: Number(f.get("trial_days") || 0),
        limits,
      },
      { onSuccess: () => form.reset() },
    );
  };
  return (
    <Card>
      <CardHeader
        title="طرح جدید"
        description="طرح به‌صورت پیش‌نویس ساخته می‌شود و پس از فعال‌سازی برای مشتریان نمایش داده می‌شود. خالی گذاشتن سقف یعنی نامحدود."
      />
      <CardBody>
        <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2">
          <Select
            label="مخاطب"
            value={audience}
            onChange={(e) => setAudience(e.target.value)}
            options={[
              { value: "agency", label: "آژانس‌ها" },
              { value: "supplier", label: "تأمین‌کنندگان" },
            ]}
          />
          <Field label="کد (لاتین)" name="code" required pattern="[a-z0-9_-]{2,40}" ltr />
          <Field label="نام طرح" name="name_fa" required minLength={2} />
          <Field
            label="قیمت هر دوره (تومان)"
            name="price"
            required
            inputMode="numeric"
            ltr
            error={formError ?? undefined}
          />
          <Select label="دوره" name="period_months" defaultValue="1" options={PERIODS} />
          <Field
            label="روزهای آزمایشی"
            name="trial_days"
            type="number"
            min={0}
            max={90}
            defaultValue={0}
            ltr
          />
          {(LIMITS[audience] ?? []).map((l) => (
            <Field key={l.key} label={l.label} name={`limit_${l.key}`} type="number" min={0} ltr />
          ))}
          <div className="sm:col-span-2">
            <Field label="توضیح" name="description_fa" />
          </div>
          <div>
            <Button type="submit" loading={create.isPending}>
              ساخت طرح
            </Button>
          </div>
          {create.error ? (
            <div className="sm:col-span-2">
              <ErrorState message={errorMessage(create.error)} />
            </div>
          ) : null}
        </form>
      </CardBody>
    </Card>
  );
}

function Plans() {
  const qc = useQueryClient();
  const plans = useQuery({
    queryKey: ["admin", "plans"],
    queryFn: () => api<Plan[]>("/admin/subscriptions/plans"),
  });
  const setStatus = useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      api<Plan>(`/admin/subscriptions/plans/${id}/status`, { method: "POST", body: { status } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "plans"] }),
  });
  return (
    <Card>
      <CardHeader title="طرح‌های اشتراک" />
      {plans.isPending ? (
        <Skeleton className="m-5 h-32" />
      ) : plans.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(plans.error)} onRetry={() => plans.refetch()} />
        </div>
      ) : plans.data.length === 0 ? (
        <EmptyState title="هنوز طرحی تعریف نشده است" />
      ) : (
        <ul className="divide-border divide-y text-sm">
          {plans.data.map((p) => {
            const st = PLAN_STATUS[p.status];
            return (
              <li
                key={p.id}
                className="flex flex-wrap items-center justify-between gap-2 px-5 py-3"
              >
                <span>
                  <span className="font-medium">{p.name_fa}</span>{" "}
                  <span className="ltr text-fg-muted inline-block text-xs">{p.code}</span>
                  <span className="text-fg-muted block text-xs">
                    {p.audience === "agency" ? "آژانس" : "تأمین‌کننده"} ·{" "}
                    {p.price_amount === 0
                      ? "رایگان"
                      : formatMoney({ amount: p.price_amount, currency: p.currency })}{" "}
                    / {PERIODS.find((x) => x.value === String(p.period_months))?.label}
                    {p.trial_days ? ` · ${p.trial_days} روز آزمایشی` : ""}
                    {Object.entries(p.limits).length
                      ? ` · ${Object.entries(p.limits)
                          .map(([k, v]) => `${LIMIT_NAME[k] ?? k}: ${v}`)
                          .join("، ")}`
                      : ""}
                  </span>
                </span>
                <span className="flex items-center gap-2">
                  {st ? <Badge tone={st.tone}>{st.label}</Badge> : null}
                  {p.status !== "active" ? (
                    <Button
                      size="sm"
                      onClick={() => setStatus.mutate({ id: p.id, status: "active" })}
                    >
                      فعال‌سازی
                    </Button>
                  ) : (
                    <Button
                      size="sm"
                      variant="outline"
                      onClick={() => setStatus.mutate({ id: p.id, status: "archived" })}
                    >
                      بایگانی
                    </Button>
                  )}
                </span>
              </li>
            );
          })}
        </ul>
      )}
      {setStatus.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(setStatus.error)} />
        </div>
      ) : null}
    </Card>
  );
}

function Subscriptions() {
  const [status, setStatus] = useState("");
  const subs = useQuery({
    queryKey: ["admin", "subscriptions", status],
    queryFn: () =>
      api<Page<AdminSubscription>>(
        `/admin/subscriptions?page_size=50${status ? `&status=${status}` : ""}`,
      ),
  });
  const invoices = useQuery({
    queryKey: ["admin", "subscriptions", "invoices"],
    queryFn: () => api<Page<Invoice>>("/admin/subscriptions/invoices?page_size=30"),
  });
  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <Card>
        <CardHeader title="مشترکان" />
        <div className="px-5 pb-3">
          <Select
            label="وضعیت"
            value={status}
            placeholder="همه"
            onChange={(e) => setStatus(e.target.value)}
            options={Object.entries(SUBSCRIPTION_STATUS).map(([value, v]) => ({
              value,
              label: v.label,
            }))}
          />
        </div>
        {subs.isPending ? (
          <Skeleton className="m-5 h-24" />
        ) : subs.error ? (
          <div className="p-5">
            <ErrorState message={errorMessage(subs.error)} />
          </div>
        ) : subs.data.items.length === 0 ? (
          <EmptyState title="مشترکی وجود ندارد" />
        ) : (
          <ul className="divide-border divide-y text-sm">
            {subs.data.items.map((s) => {
              const st = SUBSCRIPTION_STATUS[s.status];
              return (
                <li
                  key={s.id}
                  className="flex flex-wrap items-center justify-between gap-2 px-5 py-3"
                >
                  <span>
                    <span className="font-medium">{s.tenant_name_fa}</span> · {s.plan_name_fa}
                    <span className="text-fg-muted block text-xs">
                      {s.agency_id ? "آژانس" : "تأمین‌کننده"} · تا{" "}
                      {formatJalaliDate(s.current_period_end)}
                      {s.cancel_at_period_end ? " · لغو در پایان دوره" : ""}
                    </span>
                  </span>
                  {st ? <Badge tone={st.tone}>{st.label}</Badge> : null}
                </li>
              );
            })}
          </ul>
        )}
      </Card>
      <Card>
        <CardHeader
          title="آخرین صورت‌حساب‌ها"
          description="مالیات تا اعلام ضوابط سامانه مودیان صفر ثبت می‌شود."
        />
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
            {invoices.data.items.map((i) => {
              const st = INVOICE_STATUS[i.status];
              return (
                <li
                  key={i.id}
                  className="flex flex-wrap items-center justify-between gap-2 px-5 py-3"
                >
                  <span>
                    <span className="ltr inline-block font-medium">{i.number}</span> ·{" "}
                    {i.plan_name_fa}
                    <span className="text-fg-muted block text-xs">
                      {formatJalaliDateTime(i.issued_at)}
                      {i.payment_method ? ` · ${i.payment_method}` : ""}
                    </span>
                  </span>
                  <span className="flex items-center gap-2">
                    {formatMoney({ amount: i.total, currency: i.currency })}
                    {st ? <Badge tone={st.tone}>{st.label}</Badge> : null}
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

export default function PlansPage() {
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-6 xl:grid-cols-2">
        <Plans />
        <PlanForm />
      </div>
      <Subscriptions />
    </div>
  );
}
