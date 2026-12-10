"use client";

import { formatJalaliDate, formatMoney, parseIrrInput } from "@travelnet/shared";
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
  PRODUCT_STATUS,
  SERVICE_LABELS,
  Select,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { PAX_LABELS } from "@/lib/product-form";
import type { InventoryRow, PricingRule, Product } from "@/lib/types";

const ACTIONS: Record<string, { label: string; from: string[] }> = {
  submit: { label: "ارسال برای بررسی و انتشار", from: ["draft", "rejected"] },
  withdraw: { label: "بازگرداندن به پیش‌نویس", from: ["pending_review"] },
  archive: {
    label: "بایگانی",
    from: ["draft", "rejected", "published", "suspended", "pending_review"],
  },
};

export default function ProductDetailPage() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  const base = `/suppliers/current/products/${id}`;
  const product = useQuery({
    queryKey: ["supplier", "product", id],
    queryFn: () => api<Product>(base, { supplier: true }),
  });
  const action = useMutation({
    mutationFn: (a: string) => api<Product>(`${base}/${a}`, { method: "POST", supplier: true }),
    onSuccess: (p) => qc.setQueryData(["supplier", "product", id], p),
  });

  if (product.isPending) return <Skeleton className="h-40" />;
  if (product.error)
    return <ErrorState message={errorMessage(product.error)} onRetry={() => product.refetch()} />;
  const p = product.data;
  const status = PRODUCT_STATUS[p.status];

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader
          title={p.title_fa}
          description={`${SERVICE_LABELS[p.service_type]} · اعتبار از ${formatJalaliDate(p.valid_from)}${
            p.valid_to ? ` تا ${formatJalaliDate(p.valid_to)}` : ""
          }`}
          action={status ? <Badge tone={status.tone}>{status.label}</Badge> : null}
        />
        <CardBody className="flex flex-col gap-3">
          {p.moderation_note ? (
            <ErrorState message={`یادداشت کارشناس: ${p.moderation_note}`} />
          ) : null}
          {action.error ? <ErrorState message={errorMessage(action.error)} /> : null}
          <div className="flex flex-wrap gap-2">
            {Object.entries(ACTIONS)
              .filter(([, a]) => a.from.includes(p.status))
              .map(([key, a]) => (
                <Button
                  key={key}
                  size="sm"
                  variant={key === "submit" ? "primary" : "ghost"}
                  loading={action.isPending && action.variables === key}
                  onClick={() => action.mutate(key)}
                >
                  {a.label}
                </Button>
              ))}
          </div>
          <p className="text-fg-muted text-xs">
            رزرو: {p.booking_mode === "instant" ? "آنی" : "درخواستی (با تأیید شما)"} ·{" "}
            {p.refundable ? "قابل استرداد" : "غیرقابل استرداد"}
          </p>
        </CardBody>
      </Card>
      <div className="grid gap-6 xl:grid-cols-2">
        <InventoryCard productId={id} />
        <PricingCard productId={id} />
      </div>
    </div>
  );
}

function InventoryCard({ productId }: { productId: string }) {
  const qc = useQueryClient();
  const key = ["supplier", "inventory", productId];
  const list = useQuery({
    queryKey: key,
    queryFn: () =>
      api<InventoryRow[]>(`/suppliers/current/products/${productId}/inventory`, {
        supplier: true,
      }),
  });
  const [form, setForm] = useState({
    unit_code: "",
    unit_name: "",
    total: "",
    date: null as string | null,
  });
  const create = useMutation({
    mutationFn: () =>
      api<InventoryRow>(`/suppliers/current/products/${productId}/inventory`, {
        method: "POST",
        supplier: true,
        body: {
          unit_code: form.unit_code,
          unit_name: form.unit_name,
          total_units: Number(form.total),
          service_date: form.date ?? undefined,
        },
      }),
    onSuccess: () => {
      setForm({ unit_code: "", unit_name: "", total: "", date: null });
      void qc.invalidateQueries({ queryKey: key });
    },
  });
  const update = useMutation({
    mutationFn: (v: { row: InventoryRow; total: number }) =>
      api<InventoryRow>(`/suppliers/current/inventory/${v.row.id}`, {
        method: "PATCH",
        supplier: true,
        body: { version: v.row.version, total_units: v.total },
      }),
    onSettled: () => qc.invalidateQueries({ queryKey: key }),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };
  return (
    <Card>
      <CardHeader
        title="ظرفیت (موجودی)"
        description="هر ردیف: یک نوع واحد، اختیاراً برای یک تاریخ مشخص."
      />
      {list.isPending ? (
        <CardBody>
          <Skeleton className="h-20" />
        </CardBody>
      ) : !list.data?.length ? (
        <EmptyState title="ظرفیتی ثبت نشده است" />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-surface-muted text-fg-muted">
              <tr>
                <th className="px-4 py-2 text-start font-medium">واحد</th>
                <th className="px-4 py-2 text-start font-medium">تاریخ</th>
                <th className="px-4 py-2 text-start font-medium">کل</th>
                <th className="px-4 py-2 text-start font-medium">رزرو/فروش</th>
                <th className="px-4 py-2 text-start font-medium">آزاد</th>
              </tr>
            </thead>
            <tbody className="divide-border divide-y">
              {list.data.map((r) => (
                <tr key={r.id}>
                  <td className="px-4 py-2">
                    {r.unit_name} <span className="ltr text-fg-muted text-xs">{r.unit_code}</span>
                  </td>
                  <td className="px-4 py-2">
                    {r.service_date ? formatJalaliDate(r.service_date) : "همه روزها"}
                  </td>
                  <td className="px-4 py-2">
                    <input
                      type="number"
                      min={r.held_units + r.sold_units}
                      defaultValue={r.total_units}
                      aria-label="ظرفیت کل"
                      className="border-border bg-surface h-8 w-20 rounded border px-2"
                      onBlur={(e) => {
                        const n = Number(e.target.value);
                        if (n !== r.total_units) update.mutate({ row: r, total: n });
                      }}
                    />
                  </td>
                  <td className="px-4 py-2">
                    {(r.held_units + r.sold_units).toLocaleString("fa-IR")}
                  </td>
                  <td className="px-4 py-2">{r.available_units.toLocaleString("fa-IR")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <CardBody>
        <form onSubmit={submit} className="grid gap-3 md:grid-cols-2">
          {create.error || update.error ? (
            <div className="md:col-span-2">
              <ErrorState message={errorMessage(create.error ?? update.error)} />
            </div>
          ) : null}
          <Field
            label="کد واحد"
            ltr
            required
            pattern="[A-Za-z0-9_-]{1,32}"
            hint="مثلاً DBL"
            value={form.unit_code}
            onChange={(e) => setForm({ ...form, unit_code: e.target.value })}
          />
          <Field
            label="نام واحد"
            required
            value={form.unit_name}
            onChange={(e) => setForm({ ...form, unit_name: e.target.value })}
          />
          <Field
            label="تعداد"
            type="number"
            min={0}
            required
            value={form.total}
            onChange={(e) => setForm({ ...form, total: e.target.value })}
          />
          <JalaliDatePicker
            label="تاریخ (اختیاری)"
            value={form.date}
            onChange={(v) => setForm({ ...form, date: v })}
          />
          <Button type="submit" loading={create.isPending} className="md:col-span-2">
            افزودن ظرفیت
          </Button>
        </form>
      </CardBody>
    </Card>
  );
}

function PricingCard({ productId }: { productId: string }) {
  const qc = useQueryClient();
  const key = ["supplier", "pricing", productId];
  const list = useQuery({
    queryKey: key,
    queryFn: () =>
      api<PricingRule[]>(`/suppliers/current/products/${productId}/pricing-rules`, {
        supplier: true,
      }),
  });
  const [form, setForm] = useState({
    passenger_type: "adult",
    channel: "all",
    unit_code: "",
    toman: "",
    from: null as string | null,
    to: null as string | null,
    priority: "0",
  });
  const [inputError, setInputError] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: (amount: bigint) =>
      api<PricingRule>(`/suppliers/current/products/${productId}/pricing-rules`, {
        method: "POST",
        supplier: true,
        body: {
          passenger_type: form.passenger_type,
          channel: form.channel,
          unit_code: form.unit_code || undefined,
          amount: Number(amount),
          currency: "IRR",
          valid_from: form.from,
          valid_to: form.to,
          priority: Number(form.priority),
        },
      }),
    onSuccess: () => {
      setForm({ ...form, toman: "", unit_code: "" });
      void qc.invalidateQueries({ queryKey: key });
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setInputError(null);
    try {
      const amount = parseIrrInput(form.toman, "IRT");
      if (amount > BigInt(Number.MAX_SAFE_INTEGER)) throw new RangeError("too large");
      create.mutate(amount);
    } catch {
      setInputError("مبلغ را به‌صورت عدد صحیح (تومان) وارد کنید.");
    }
  };
  return (
    <Card>
      <CardHeader
        title="قیمت‌گذاری"
        description="قیمت‌ها به ریال ذخیره و به تومان نمایش داده می‌شوند."
      />
      {list.isPending ? (
        <CardBody>
          <Skeleton className="h-20" />
        </CardBody>
      ) : !list.data?.length ? (
        <EmptyState title="قانون قیمتی ثبت نشده است" />
      ) : (
        <ul className="divide-border divide-y text-sm">
          {list.data.map((r) => (
            <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 px-5 py-2">
              <span>
                {PAX_LABELS[r.passenger_type]}{" "}
                {r.unit_code ? <span className="ltr">({r.unit_code})</span> : null}
              </span>
              <strong>{formatMoney({ amount: r.amount, currency: r.currency })}</strong>
              <span className="text-fg-muted text-xs">
                {formatJalaliDate(r.valid_from)} تا {formatJalaliDate(r.valid_to)}
                {r.channel !== "all" ? ` · ${r.channel === "b2b" ? "آژانس‌ها" : "مسافران"}` : ""}
                {r.priority ? ` · اولویت ${r.priority}` : ""}
              </span>
            </li>
          ))}
        </ul>
      )}
      <CardBody>
        <form onSubmit={submit} className="grid gap-3 md:grid-cols-2">
          {inputError || create.error ? (
            <div className="md:col-span-2">
              <ErrorState message={inputError ?? errorMessage(create.error)} />
            </div>
          ) : null}
          <Select
            label="نوع مسافر"
            value={form.passenger_type}
            onChange={(e) => setForm({ ...form, passenger_type: e.target.value })}
            options={Object.entries(PAX_LABELS).map(([value, label]) => ({ value, label }))}
          />
          <Field
            label="مبلغ (تومان)"
            ltr
            inputMode="numeric"
            required
            value={form.toman}
            onChange={(e) => setForm({ ...form, toman: e.target.value })}
          />
          <JalaliDatePicker
            label="از تاریخ"
            value={form.from}
            onChange={(v) => setForm({ ...form, from: v })}
          />
          <JalaliDatePicker
            label="تا تاریخ"
            value={form.to}
            minISO={form.from ?? undefined}
            onChange={(v) => setForm({ ...form, to: v })}
          />
          <Select
            label="کانال فروش"
            value={form.channel}
            onChange={(e) => setForm({ ...form, channel: e.target.value })}
            options={[
              { value: "all", label: "همه" },
              { value: "b2c", label: "مسافران" },
              { value: "b2b", label: "آژانس‌ها" },
            ]}
          />
          <Field
            label="کد واحد (اختیاری)"
            ltr
            value={form.unit_code}
            onChange={(e) => setForm({ ...form, unit_code: e.target.value })}
          />
          <Field
            label="اولویت"
            type="number"
            min={-1000}
            max={1000}
            value={form.priority}
            onChange={(e) => setForm({ ...form, priority: e.target.value })}
          />
          <Button
            type="submit"
            loading={create.isPending}
            disabled={!form.from || !form.to}
            className="md:col-span-2 md:mt-[1.6rem]"
          >
            افزودن قیمت
          </Button>
        </form>
      </CardBody>
    </Card>
  );
}
