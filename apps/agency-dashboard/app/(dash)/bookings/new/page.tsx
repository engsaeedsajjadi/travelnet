"use client";

import { formatJalaliDate, formatJalaliDateTime, formatMoney } from "@travelnet/shared";
import {
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  Field,
  JalaliDatePicker,
  Select,
  SERVICE_LABELS,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useRef, useState, type FormEvent } from "react";
import {
  PAX_LABELS,
  counts,
  newIdempotencyKey,
  passengerErrors,
  passengerPayload,
  resizePassengers,
  type PassengerForm,
  type PaxType,
} from "@/lib/booking";
import type { AvailabilityRow, Booking, Page, PriceLock, Product, Quote } from "@/lib/types";

const COUNT_OPTIONS = (min: number) =>
  Array.from({ length: 10 - min }, (_, i) => ({
    value: String(i + min),
    label: (i + min).toLocaleString("fa-IR"),
  }));

function todayISO(): string {
  return new Date().toISOString().slice(0, 10);
}

export default function NewBookingPage() {
  return (
    <Suspense fallback={<Skeleton className="h-40" />}>
      <NewBooking />
    </Suspense>
  );
}

function NewBooking() {
  const sp = useSearchParams();
  const productId = sp.get("product");
  const lockId = sp.get("lock");
  if (!productId && !lockId) {
    return (
      <Card>
        <EmptyState
          title="محصولی انتخاب نشده است"
          description="از بازارگاه یک محصول یا از استعلام‌ها یک قیمت قفل‌شده را انتخاب کنید."
        />
      </Card>
    );
  }
  return <BookingForm productId={productId} lockId={lockId} />;
}

function BookingForm({ productId, lockId }: { productId: string | null; lockId: string | null }) {
  const router = useRouter();
  const product = useQuery({
    queryKey: ["marketplace", "product", productId],
    queryFn: () => api<Product>(`/marketplace/products/${productId}`, { agency: true }),
    enabled: !!productId,
  });
  const lock = useQuery({
    queryKey: ["marketplace", "price-lock", lockId],
    queryFn: async () => {
      const page = await api<Page<PriceLock>>(`/marketplace/price-locks?page_size=100`, {
        agency: true,
      });
      return page.items.find((l) => l.id === lockId) ?? null;
    },
    enabled: !!lockId,
  });
  const lockTerms = (lock.data?.terms ?? {}) as Record<string, unknown>;

  const [serviceDate, setServiceDate] = useState<string | null>(null);
  const [unitCode, setUnitCode] = useState("");
  const [units, setUnits] = useState("1");
  const [pax, setPax] = useState<PassengerForm[]>(() =>
    resizePassengers([], { adult: 1, child: 0, infant: 0 }),
  );
  const [contactName, setContactName] = useState("");
  const [contactMobile, setContactMobile] = useState("");
  const [notes, setNotes] = useState("");
  const [errors, setErrors] = useState<Record<number, string>>({});
  // One key per distinct request: a retry of the same request reuses it, so it can never
  // create a second booking; any change to the form starts a new attempt.
  const attempt = useRef<{ body: string; key: string } | null>(null);

  const lockCounts = lock.data
    ? {
        adult: Number(lockTerms.adults ?? 0),
        child: Number(lockTerms.children ?? 0),
        infant: Number(lockTerms.infants ?? 0),
      }
    : null;
  const c = lockCounts ?? counts(pax);
  if (lockCounts && JSON.stringify(counts(pax)) !== JSON.stringify(lockCounts)) {
    setPax(resizePassengers(pax, lockCounts));
  }

  const availability = useQuery({
    queryKey: ["marketplace", "availability", productId, serviceDate],
    queryFn: () =>
      api<AvailabilityRow[]>(
        `/marketplace/products/${productId}/availability?service_date=${serviceDate}`,
        { agency: true },
      ),
    enabled: !!productId && !!serviceDate,
  });
  const unitRows = availability.data ?? [];
  const usesUnits = unitRows.length > 0;
  const chosenUnit = usesUnits ? unitCode || unitRows[0]?.unit_code || "" : "";

  const quoteParams = useMemo(() => {
    if (!serviceDate) return null;
    const p = new URLSearchParams({ service_date: serviceDate });
    if (chosenUnit) p.set("unit_code", chosenUnit);
    if (usesUnits) p.set("units", units);
    else {
      p.set("adults", String(c.adult));
      p.set("children", String(c.child));
      p.set("infants", String(c.infant));
    }
    return p.toString();
  }, [serviceDate, chosenUnit, usesUnits, units, c.adult, c.child, c.infant]);
  const quote = useQuery({
    queryKey: ["marketplace", "quote", productId, quoteParams],
    queryFn: () =>
      api<Quote>(`/marketplace/products/${productId}/quote?${quoteParams}`, { agency: true }),
    enabled: !!productId && !!quoteParams && !availability.isPending,
    retry: false,
  });

  const create = useMutation({
    mutationFn: ({ body, key }: { body: Record<string, unknown>; key: string }) =>
      api<Booking>("/agencies/current/bookings", {
        method: "POST",
        body,
        agency: true,
        idempotencyKey: key,
      }),
    onSuccess: (b) => router.push(`/bookings/${b.id}`),
  });

  const setCount = (t: PaxType, n: number) => setPax(resizePassengers(pax, { ...c, [t]: n }));
  const update = (i: number, patch: Partial<PassengerForm>) =>
    setPax(pax.map((p, j) => (j === i ? { ...p, ...patch } : p)));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const errs = passengerErrors(pax);
    setErrors(errs);
    if (Object.keys(errs).length) return;
    const body: Record<string, unknown> = {
      adults: c.adult,
      children: c.child,
      infants: c.infant,
      passengers: pax.map(passengerPayload),
      contact_name: contactName.trim() || null,
      contact_mobile: contactMobile.trim() || null,
      notes: notes.trim() || null,
    };
    if (lockId) body.price_lock_id = lockId;
    else
      body.items = [
        {
          product_id: productId,
          service_date: serviceDate,
          unit_code: chosenUnit || null,
          units: usesUnits ? Number(units) : 0,
        },
      ];
    const raw = JSON.stringify(body);
    if (attempt.current?.body !== raw) attempt.current = { body: raw, key: newIdempotencyKey() };
    create.mutate({ body, key: attempt.current.key });
  };

  if ((productId && product.isPending) || (lockId && lock.isPending)) {
    return <Skeleton className="h-40" />;
  }
  if (product.error || lock.error) {
    return <ErrorState message={errorMessage(product.error ?? lock.error)} />;
  }
  if (lockId && !lock.data) {
    return <ErrorState message="قیمت قفل‌شده پیدا نشد." />;
  }
  if (lock.data && lock.data.status !== "active") {
    return <ErrorState message="این قیمت قفل‌شده دیگر قابل استفاده نیست." />;
  }

  const p = product.data;
  const title = p ? p.title_fa : String(lockTerms.title ?? "استعلام");
  const canSubmit = lockId ? true : !!serviceDate && !!quote.data;

  return (
    <form onSubmit={submit} className="flex flex-col gap-6" noValidate>
      <Card>
        <CardHeader
          title={`رزرو: ${title}`}
          description={
            p
              ? `${SERVICE_LABELS[p.service_type] ?? p.service_type} · ${p.supplier.name_fa}`
              : lock.data
                ? `قیمت قفل‌شده تا ${formatJalaliDateTime(lock.data.expires_at)} · تاریخ خدمت ${formatJalaliDate(String(lockTerms.start_date))}`
                : undefined
          }
        />
        <CardBody>
          {p ? (
            <div className="grid gap-4 sm:grid-cols-3">
              <JalaliDatePicker
                label="تاریخ خدمت"
                value={serviceDate}
                onChange={setServiceDate}
                minISO={todayISO()}
              />
              {usesUnits ? (
                <>
                  <Select
                    label="نوع واحد"
                    value={chosenUnit}
                    onChange={(e) => setUnitCode(e.target.value)}
                    options={unitRows.map((u) => ({
                      value: u.unit_code,
                      label: `${u.unit_name} (${u.available_units.toLocaleString("fa-IR")} خالی)`,
                    }))}
                  />
                  <Select
                    label="تعداد واحد"
                    value={units}
                    onChange={(e) => setUnits(e.target.value)}
                    options={COUNT_OPTIONS(1)}
                  />
                </>
              ) : serviceDate && availability.data ? (
                <p className="text-fg-muted text-sm sm:col-span-2">
                  ظرفیت این محصول در تراول‌نت مدیریت نمی‌شود؛ درخواست شما برای تأیید به تأمین‌کننده
                  ارسال می‌شود.
                </p>
              ) : null}
            </div>
          ) : null}
          <div className="mt-4 grid gap-4 sm:grid-cols-3">
            {(["adult", "child", "infant"] as const).map((t) => (
              <Select
                key={t}
                label={`تعداد ${PAX_LABELS[t]}`}
                value={String(c[t])}
                disabled={!!lockCounts}
                onChange={(e) => setCount(t, Number(e.target.value))}
                options={COUNT_OPTIONS(t === "adult" ? 1 : 0)}
              />
            ))}
          </div>
          <div className="mt-4 text-sm">
            {lock.data ? (
              <p>
                مبلغ توافق‌شده:{" "}
                <strong>
                  {formatMoney({ amount: lock.data.amount, currency: lock.data.currency })}
                </strong>
                . قیمت قفل‌شده رزرو نیست؛ پس از ثبت، تأمین‌کننده باید رزرو را تأیید کند.
              </p>
            ) : quote.data ? (
              <p>
                مبلغ برآوردی:{" "}
                <strong>
                  {formatMoney({ amount: quote.data.total, currency: quote.data.currency })}
                </strong>
                . قیمت هنگام ثبت دوباره محاسبه می‌شود.
              </p>
            ) : quote.error ? (
              <ErrorState message={errorMessage(quote.error)} />
            ) : serviceDate ? (
              <Skeleton className="h-6 w-48" />
            ) : (
              <p className="text-fg-muted">تاریخ خدمت را انتخاب کنید.</p>
            )}
          </div>
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="مسافران"
          description="شماره مدرک رمزنگاری‌شده ذخیره می‌شود و فقط برای شما و تأمین‌کننده قابل مشاهده است."
        />
        <CardBody>
          <div className="flex flex-col gap-6">
            {pax.map((p, i) => (
              <fieldset key={i} className="border-border rounded-md border p-4">
                <legend className="px-2 text-sm font-medium">
                  مسافر {(i + 1).toLocaleString("fa-IR")} — {PAX_LABELS[p.pax_type]}
                </legend>
                <div className="grid gap-3 sm:grid-cols-3">
                  <Field
                    label="نام"
                    value={p.first_name}
                    onChange={(e) => update(i, { first_name: e.target.value })}
                  />
                  <Field
                    label="نام خانوادگی"
                    value={p.last_name}
                    onChange={(e) => update(i, { last_name: e.target.value })}
                  />
                  <Select
                    label="جنسیت"
                    value={p.gender}
                    onChange={(e) =>
                      update(i, { gender: e.target.value as PassengerForm["gender"] })
                    }
                    options={[
                      { value: "", label: "—" },
                      { value: "male", label: "مرد" },
                      { value: "female", label: "زن" },
                    ]}
                  />
                  <Field
                    label="نام لاتین (اختیاری)"
                    ltr
                    value={p.first_name_en}
                    onChange={(e) => update(i, { first_name_en: e.target.value })}
                  />
                  <Field
                    label="نام خانوادگی لاتین (اختیاری)"
                    ltr
                    value={p.last_name_en}
                    onChange={(e) => update(i, { last_name_en: e.target.value })}
                  />
                  <Select
                    label="نوع مدرک"
                    value={p.document_type}
                    onChange={(e) =>
                      update(i, {
                        document_type: e.target.value as PassengerForm["document_type"],
                        nationality: e.target.value === "national_id" ? "IR" : p.nationality,
                      })
                    }
                    options={[
                      { value: "national_id", label: "کد ملی" },
                      { value: "passport", label: "گذرنامه" },
                    ]}
                  />
                  <Field
                    label={p.document_type === "passport" ? "شماره گذرنامه" : "کد ملی"}
                    ltr
                    inputMode={p.document_type === "national_id" ? "numeric" : "text"}
                    autoComplete="off"
                    value={p.document_number}
                    onChange={(e) => update(i, { document_number: e.target.value })}
                  />
                  {p.document_type === "passport" ? (
                    <Field
                      label="کد کشور صادرکننده (مثل IR)"
                      ltr
                      maxLength={2}
                      value={p.nationality}
                      onChange={(e) => update(i, { nationality: e.target.value.toUpperCase() })}
                    />
                  ) : null}
                  {p.pax_type !== "adult" || p.document_type === "passport" ? (
                    <JalaliDatePicker
                      label="تاریخ تولد"
                      value={p.birth_date}
                      onChange={(v) => update(i, { birth_date: v })}
                    />
                  ) : null}
                </div>
                {errors[i] ? (
                  <p role="alert" className="text-danger mt-2 text-sm">
                    {errors[i]}
                  </p>
                ) : null}
              </fieldset>
            ))}
          </div>
        </CardBody>
      </Card>

      <Card>
        <CardHeader
          title="اطلاعات تماس"
          description="خالی بگذارید تا از نام و موبایل شما استفاده شود."
        />
        <CardBody>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field
              label="نام تماس"
              value={contactName}
              onChange={(e) => setContactName(e.target.value)}
            />
            <Field
              label="موبایل تماس"
              ltr
              inputMode="tel"
              value={contactMobile}
              onChange={(e) => setContactMobile(e.target.value)}
            />
            <div className="sm:col-span-2">
              <Field
                label="توضیحات برای تأمین‌کننده"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
              />
            </div>
          </div>
          {create.error ? (
            <div className="mt-4">
              <ErrorState message={errorMessage(create.error)} />
            </div>
          ) : null}
          <div className="mt-5 flex flex-wrap items-center gap-3">
            <Button type="submit" loading={create.isPending} disabled={!canSubmit}>
              ثبت رزرو
            </Button>
            <span className="text-fg-muted text-sm">
              در این مرحله پرداختی انجام نمی‌شود. رزرو فقط با تأیید تأمین‌کننده یا از ظرفیت
              تخصیص‌یافته او قطعی می‌شود.
            </span>
          </div>
        </CardBody>
      </Card>
    </form>
  );
}
