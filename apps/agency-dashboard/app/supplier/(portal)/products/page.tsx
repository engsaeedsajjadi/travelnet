"use client";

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
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import {
  EMPTY_PRODUCT,
  toProductPayload,
  type ProductFormState,
  type ServiceType,
} from "@/lib/product-form";
import type { Capability, Page, Product } from "@/lib/types";
import { useCities } from "@/lib/use-supplier";

export default function ProductsPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: ["supplier", "products"],
    queryFn: () =>
      api<Page<Product>>("/suppliers/current/products?page_size=100", { supplier: true }),
  });
  const caps = useQuery({
    queryKey: ["supplier", "caps"],
    queryFn: () => api<Capability[]>("/suppliers/current/capabilities", { supplier: true }),
  });
  const cities = useCities();
  const cityOptions = (cities.data ?? []).map((c) => ({
    value: c.id,
    label: c.iata_code ? `${c.name_fa} (${c.iata_code})` : c.name_fa,
  }));
  const [f, setF] = useState<ProductFormState>(EMPTY_PRODUCT);
  const set = <K extends keyof ProductFormState>(k: K, v: ProductFormState[K]) =>
    setF((prev) => ({ ...prev, [k]: v }));
  const text = (k: keyof ProductFormState) => (e: { target: { value: string } }) =>
    set(k, e.target.value as never);

  const services = (caps.data ?? []).map((c) => c.service_type as ServiceType);
  const st: ServiceType | undefined = services.includes(f.service_type)
    ? f.service_type
    : services[0];
  const create = useMutation({
    mutationFn: () =>
      api<Product>("/suppliers/current/products", {
        method: "POST",
        body: toProductPayload({ ...f, service_type: st ?? f.service_type }),
        supplier: true,
      }),
    onSuccess: (p) => {
      void qc.invalidateQueries({ queryKey: ["supplier", "products"] });
      router.push(`/supplier/products/${p.id}`);
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };

  return (
    <div className="grid gap-6 xl:grid-cols-[1fr_26rem]">
      <Card>
        <CardHeader title="محصولات" description="پس از تأیید کارشناس تراول‌نت منتشر می‌شوند." />
        {list.isPending ? (
          <CardBody>
            <Skeleton className="h-32" />
          </CardBody>
        ) : list.error ? (
          <CardBody>
            <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />
          </CardBody>
        ) : list.data.items.length === 0 ? (
          <EmptyState
            title="هنوز محصولی ثبت نکرده‌اید"
            description="از فرم کنار، اولین محصول را بسازید."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-surface-muted text-fg-muted">
                <tr>
                  <th className="px-5 py-3 text-start font-medium">عنوان</th>
                  <th className="px-5 py-3 text-start font-medium">نوع</th>
                  <th className="px-5 py-3 text-start font-medium">نمایش</th>
                  <th className="px-5 py-3 text-start font-medium">وضعیت</th>
                </tr>
              </thead>
              <tbody className="divide-border divide-y">
                {list.data.items.map((p) => (
                  <tr key={p.id}>
                    <td className="px-5 py-3">
                      <Link className="text-accent underline" href={`/supplier/products/${p.id}`}>
                        {p.title_fa}
                      </Link>
                    </td>
                    <td className="px-5 py-3">{SERVICE_LABELS[p.service_type]}</td>
                    <td className="px-5 py-3">
                      {p.visibility === "public"
                        ? "عمومی"
                        : p.visibility === "b2b"
                          ? "فقط آژانس‌ها"
                          : "خصوصی"}
                    </td>
                    <td className="px-5 py-3">
                      <Badge tone={PRODUCT_STATUS[p.status]?.tone ?? "neutral"}>
                        {PRODUCT_STATUS[p.status]?.label ?? p.status}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card>
        <CardHeader title="محصول جدید" />
        <CardBody>
          {services.length === 0 && !caps.isPending ? (
            <EmptyState title="هیچ خدمتی برای شما فعال نیست" />
          ) : (
            <form onSubmit={submit} className="flex flex-col gap-3">
              {create.error ? <ErrorState message={errorMessage(create.error)} /> : null}
              <Select
                label="نوع خدمت"
                value={st ?? ""}
                onChange={(e) => set("service_type", e.target.value as ServiceType)}
                options={services.map((s) => ({ value: s, label: SERVICE_LABELS[s] ?? s }))}
              />
              <Field
                label="عنوان"
                required
                minLength={2}
                value={f.title_fa}
                onChange={text("title_fa")}
              />
              <Select
                label="نمایش"
                value={f.visibility}
                onChange={(e) =>
                  set("visibility", e.target.value as ProductFormState["visibility"])
                }
                options={[
                  { value: "public", label: "عمومی (مسافران و آژانس‌ها)" },
                  { value: "b2b", label: "فقط آژانس‌ها" },
                  { value: "private", label: "خصوصی" },
                ]}
              />
              <JalaliDatePicker
                label="اعتبار از"
                value={f.valid_from}
                onChange={(v) => set("valid_from", v)}
              />
              <JalaliDatePicker
                label="اعتبار تا (اختیاری)"
                value={f.valid_to}
                minISO={f.valid_from ?? undefined}
                onChange={(v) => set("valid_to", v)}
              />

              {st === "hotel" || st === "transfer" ? (
                <Select
                  label="شهر"
                  required
                  value={f.city_id}
                  onChange={text("city_id")}
                  placeholder="انتخاب شهر"
                  options={cityOptions}
                />
              ) : null}
              {st === "hotel" ? (
                <>
                  <Select
                    label="ستاره"
                    value={f.star_rating}
                    onChange={text("star_rating")}
                    placeholder="—"
                    options={[1, 2, 3, 4, 5].map((n) => ({
                      value: String(n),
                      label: `${n} ستاره`,
                    }))}
                  />
                  <Field label="نشانی" value={f.address} onChange={text("address")} />
                </>
              ) : null}
              {st === "transfer" ? (
                <>
                  <Field
                    label="نوع خودرو"
                    required
                    value={f.vehicle_type}
                    onChange={text("vehicle_type")}
                  />
                  <Field
                    label="حداکثر مسافر"
                    type="number"
                    min={1}
                    max={60}
                    required
                    value={f.max_passengers}
                    onChange={text("max_passengers")}
                  />
                  <Select
                    label="محل سوار شدن"
                    value={f.pickup_kind}
                    onChange={text("pickup_kind")}
                    options={[
                      { value: "airport", label: "فرودگاه" },
                      { value: "station", label: "ایستگاه" },
                      { value: "hotel", label: "هتل" },
                      { value: "address", label: "نشانی" },
                    ]}
                  />
                </>
              ) : null}
              {st === "tour" ? (
                <>
                  <Select
                    label="مبدأ (اختیاری)"
                    value={f.origin_city_id}
                    onChange={text("origin_city_id")}
                    placeholder="—"
                    options={cityOptions}
                  />
                  <Select
                    label="مقصد"
                    required
                    value={f.destination_city_id}
                    onChange={text("destination_city_id")}
                    placeholder="انتخاب شهر"
                    options={cityOptions}
                  />
                  <JalaliDatePicker
                    label="تاریخ رفت"
                    value={f.start_date}
                    onChange={(v) => set("start_date", v)}
                  />
                  <JalaliDatePicker
                    label="تاریخ برگشت"
                    value={f.end_date}
                    minISO={f.start_date ?? undefined}
                    onChange={(v) => set("end_date", v)}
                  />
                </>
              ) : null}
              {st === "flight" ? (
                <>
                  <Field
                    label="کد ایرلاین (IATA)"
                    ltr
                    required
                    pattern="[A-Za-z0-9]{2,3}"
                    value={f.airline_code}
                    onChange={text("airline_code")}
                  />
                  <Field
                    label="شماره پرواز"
                    ltr
                    required
                    value={f.number}
                    onChange={text("number")}
                  />
                  <Field
                    label="فرودگاه مبدأ (IATA)"
                    ltr
                    required
                    pattern="[A-Za-z]{3}"
                    value={f.origin_iata}
                    onChange={text("origin_iata")}
                  />
                  <Field
                    label="فرودگاه مقصد (IATA)"
                    ltr
                    required
                    pattern="[A-Za-z]{3}"
                    value={f.destination_iata}
                    onChange={text("destination_iata")}
                  />
                  <Select
                    label="کلاس"
                    value={f.cabin_class}
                    onChange={text("cabin_class")}
                    options={[
                      { value: "economy", label: "اکونومی" },
                      { value: "premium_economy", label: "اکونومی ممتاز" },
                      { value: "business", label: "بیزینس" },
                      { value: "first", label: "فرست" },
                    ]}
                  />
                </>
              ) : null}
              {st === "train" || st === "bus" ? (
                <>
                  <Field
                    label="شرکت حمل‌ونقل"
                    required
                    value={f.operator_name}
                    onChange={text("operator_name")}
                  />
                  {st === "train" ? (
                    <Field
                      label="شماره قطار"
                      ltr
                      required
                      value={f.number}
                      onChange={text("number")}
                    />
                  ) : null}
                  <Select
                    label="مبدأ"
                    required
                    value={f.origin_city_id}
                    onChange={text("origin_city_id")}
                    placeholder="انتخاب شهر"
                    options={cityOptions}
                  />
                  <Select
                    label="مقصد"
                    required
                    value={f.destination_city_id}
                    onChange={text("destination_city_id")}
                    placeholder="انتخاب شهر"
                    options={cityOptions}
                  />
                </>
              ) : null}
              {st === "flight" || st === "train" || st === "bus" ? (
                <>
                  <Field
                    label="زمان حرکت (به وقت تهران)"
                    type="datetime-local"
                    ltr
                    required
                    value={f.departure_at}
                    onChange={text("departure_at")}
                  />
                  <Field
                    label="زمان رسیدن"
                    type="datetime-local"
                    ltr
                    required={st !== "bus"}
                    value={f.arrival_at}
                    onChange={text("arrival_at")}
                  />
                </>
              ) : null}
              <label className="flex items-center gap-2 text-sm">
                <input
                  type="checkbox"
                  checked={f.refundable}
                  onChange={(e) => set("refundable", e.target.checked)}
                />
                قابل استرداد
              </label>
              <Button type="submit" loading={create.isPending} disabled={!f.valid_from}>
                ذخیره به‌عنوان پیش‌نویس
              </Button>
            </form>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
