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
  JalaliDatePicker,
  RFQ_STATUS,
  SERVICE_LABELS,
  Select,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import {
  AUDIENCE_LABELS,
  VALIDITY_OPTIONS,
  hoursFromNow,
  paxSummary,
  tomanToRials,
} from "@/lib/marketplace";
import type { Page, Partnership, Rfq, RfqDetail, SupplierDirectoryEntry } from "@/lib/types";
import { useCurrentAgency } from "@/lib/use-agency";
import { useCities } from "@/lib/use-supplier";

const EMPTY = {
  service_type: "hotel",
  title: "",
  details: "",
  origin_city_id: "",
  destination_city_id: "",
  start_date: null as string | null,
  end_date: null as string | null,
  adults: "2",
  children: "0",
  infants: "0",
  units: "0",
  budget: "",
  audience: "all",
  target_supplier_id: "",
  window: "72",
};

export default function RfqsPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const agency = useCurrentAgency();
  const cities = useCities();
  const [f, setF] = useState(EMPTY);
  const [formError, setFormError] = useState<string | null>(null);
  const set = (k: keyof typeof EMPTY, v: string | null) => setF((p) => ({ ...p, [k]: v }));

  const list = useQuery({
    queryKey: ["marketplace", "rfqs"],
    queryFn: () => api<Page<Rfq>>("/marketplace/rfqs?page_size=50", { agency: true }),
  });
  const partners = useQuery({
    queryKey: ["agency", "partnerships", "active"],
    queryFn: () =>
      api<Page<Partnership>>("/marketplace/partnerships?status=active&page_size=100", {
        agency: true,
      }),
    enabled: agency.data?.status === "verified",
  });
  const suppliers = useQuery({
    queryKey: ["marketplace", "suppliers", f.service_type],
    queryFn: () =>
      api<Page<SupplierDirectoryEntry>>(
        `/marketplace/suppliers?page_size=100&service_type=${f.service_type}`,
        { agency: true },
      ),
    enabled: f.audience === "supplier",
  });
  const create = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api<RfqDetail>("/marketplace/rfqs", { method: "POST", body, agency: true }),
    onSuccess: (r) => {
      void qc.invalidateQueries({ queryKey: ["marketplace", "rfqs"] });
      router.push(`/marketplace/rfqs/${r.id}`);
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!f.start_date) return setFormError("تاریخ شروع را انتخاب کنید.");
    let budget: number | null = null;
    try {
      budget = f.budget.trim() ? tomanToRials(f.budget) : null;
    } catch {
      return setFormError("بودجه را به تومان و به‌صورت عدد صحیح وارد کنید.");
    }
    create.mutate({
      service_type: f.service_type,
      title: f.title,
      details: f.details || null,
      origin_city_id: f.origin_city_id || null,
      destination_city_id: f.destination_city_id || null,
      start_date: f.start_date,
      end_date: f.end_date,
      adults: Number(f.adults) || 0,
      children: Number(f.children) || 0,
      infants: Number(f.infants) || 0,
      units: Number(f.units) || 0,
      budget_amount: budget,
      audience: f.audience,
      target_supplier_id: f.audience === "supplier" ? f.target_supplier_id || null : null,
      expires_at: hoursFromNow(f.window),
    });
  };

  const cityOptions = [
    { value: "", label: "—" },
    ...(cities.data ?? []).map((c) => ({ value: c.id, label: c.name_fa })),
  ];
  const verified = agency.data?.status === "verified";
  const hasPartners = (partners.data?.total ?? 0) > 0;

  return (
    <div className="grid gap-6 xl:grid-cols-[1fr_28rem]">
      <Card>
        <CardHeader
          title="استعلام‌ها (RFQ)"
          description="درخواست قیمت از تأمین‌کنندگان برای گروه‌ها و سفرهای خاص."
        />
        {list.isPending ? (
          <Skeleton className="m-5 h-32" />
        ) : list.error ? (
          <div className="p-5">
            <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />
          </div>
        ) : list.data.items.length === 0 ? (
          <EmptyState title="هنوز استعلامی ثبت نکرده‌اید" />
        ) : (
          <ul className="divide-border divide-y">
            {list.data.items.map((r) => (
              <li
                key={r.id}
                className="flex flex-wrap items-center justify-between gap-2 px-5 py-4"
              >
                <div>
                  <Link href={`/marketplace/rfqs/${r.id}`} className="font-medium hover:underline">
                    {r.title}
                  </Link>
                  <p className="text-fg-muted text-sm">
                    <span className="ltr inline-block">{r.reference}</span> ·{" "}
                    {SERVICE_LABELS[r.service_type]} · {formatJalaliDate(r.start_date)} ·{" "}
                    {paxSummary(r)}
                  </p>
                  <p className="text-fg-muted text-xs">
                    مهلت پیشنهاد: {formatJalaliDateTime(r.expires_at)}
                    {r.budget_amount
                      ? ` · بودجه ${formatMoney({ amount: r.budget_amount, currency: r.currency })}`
                      : ""}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-fg-muted text-sm">
                    {r.offer_count.toLocaleString("fa-IR")} پیشنهاد
                  </span>
                  <Badge tone={RFQ_STATUS[r.status]?.tone ?? "neutral"}>
                    {RFQ_STATUS[r.status]?.label ?? r.status}
                  </Badge>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card>
        <CardHeader title="استعلام جدید" />
        <CardBody>
          {!verified ? (
            <EmptyState title="ثبت استعلام پس از احراز آژانس ممکن است" />
          ) : (
            <form onSubmit={submit} className="flex flex-col gap-3">
              {formError || create.error ? (
                <ErrorState message={formError ?? errorMessage(create.error)} />
              ) : null}
              <Select
                label="نوع خدمت"
                value={f.service_type}
                onChange={(e) => set("service_type", e.target.value)}
                options={Object.entries(SERVICE_LABELS).map(([value, label]) => ({ value, label }))}
              />
              <Field
                label="عنوان"
                required
                minLength={3}
                maxLength={200}
                value={f.title}
                onChange={(e) => set("title", e.target.value)}
              />
              <div className="grid grid-cols-2 gap-3">
                <Select
                  label="مبدأ"
                  value={f.origin_city_id}
                  onChange={(e) => set("origin_city_id", e.target.value)}
                  options={cityOptions}
                />
                <Select
                  label="مقصد"
                  value={f.destination_city_id}
                  onChange={(e) => set("destination_city_id", e.target.value)}
                  options={cityOptions}
                />
              </div>
              <JalaliDatePicker
                label="تاریخ شروع"
                value={f.start_date}
                onChange={(v) => set("start_date", v)}
              />
              <JalaliDatePicker
                label="تاریخ پایان (اختیاری)"
                value={f.end_date}
                onChange={(v) => set("end_date", v)}
                minISO={f.start_date ?? undefined}
              />
              <div className="grid grid-cols-4 gap-2">
                {(
                  [
                    ["adults", "بزرگسال"],
                    ["children", "کودک"],
                    ["infants", "نوزاد"],
                    ["units", "واحد/اتاق"],
                  ] as const
                ).map(([k, label]) => (
                  <Field
                    key={k}
                    label={label}
                    type="number"
                    min={0}
                    max={500}
                    value={f[k]}
                    onChange={(e) => set(k, e.target.value)}
                  />
                ))}
              </div>
              <Field
                label="بودجه کل (تومان، اختیاری)"
                inputMode="numeric"
                value={f.budget}
                onChange={(e) => set("budget", e.target.value)}
              />
              <Field
                label="توضیحات"
                maxLength={4000}
                value={f.details}
                onChange={(e) => set("details", e.target.value)}
              />
              <Select
                label="ارسال برای"
                value={f.audience}
                onChange={(e) => set("audience", e.target.value)}
                options={Object.entries(AUDIENCE_LABELS)
                  .filter(([v]) => v !== "partners" || hasPartners)
                  .map(([value, label]) => ({ value, label }))}
              />
              {f.audience === "supplier" ? (
                <Select
                  label="تأمین‌کننده"
                  required
                  value={f.target_supplier_id}
                  onChange={(e) => set("target_supplier_id", e.target.value)}
                  options={[
                    { value: "", label: "انتخاب کنید" },
                    ...(suppliers.data?.items ?? []).map((s) => ({
                      value: s.id,
                      label: s.name_fa,
                    })),
                  ]}
                />
              ) : null}
              <Select
                label="مهلت دریافت پیشنهاد"
                value={f.window}
                onChange={(e) => set("window", e.target.value)}
                options={VALIDITY_OPTIONS.filter((o) => Number(o.value) >= 6)}
              />
              <Button type="submit" disabled={create.isPending}>
                ارسال استعلام
              </Button>
            </form>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
