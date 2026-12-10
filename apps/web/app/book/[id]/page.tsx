"use client";

import { isApiError, type Schemas } from "@travelnet/contracts";
import {
  formatJalaliDate,
  PAX_LABELS,
  passengerErrors,
  passengerPayload,
  resizePassengers,
  toPersianDigits,
  type PassengerForm,
  type PaxType,
} from "@travelnet/shared";
import {
  Button,
  Card,
  CardBody,
  CardHeader,
  ErrorState,
  Field,
  JalaliDatePicker,
  Select,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useRef, useState, type FormEvent } from "react";
import { SiteFooter, SiteHeader } from "@/components/site-header";
import { loginHref } from "@/lib/next-path";

type Product = Schemas["ProductOut"];
type Booking = Schemas["BookingOut"];
const PER_UNIT = new Set(["hotel", "transfer"]);
const today = () => new Date().toISOString().slice(0, 10);

function Counter({
  label,
  value,
  min,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  onChange: (n: number) => void;
}) {
  return (
    <div className="flex items-center justify-between gap-3 text-sm">
      <span>{label}</span>
      <span className="flex items-center gap-2">
        <Button
          type="button"
          size="sm"
          variant="outline"
          aria-label={`کم کردن ${label}`}
          disabled={value <= min}
          onClick={() => onChange(value - 1)}
        >
          −
        </Button>
        <span className="w-6 text-center" aria-live="polite">
          {toPersianDigits(value)}
        </span>
        <Button
          type="button"
          size="sm"
          variant="outline"
          aria-label={`افزودن ${label}`}
          disabled={value >= 9}
          onClick={() => onChange(value + 1)}
        >
          +
        </Button>
      </span>
    </div>
  );
}

function BookForm() {
  const { id } = useParams<{ id: string }>();
  const sp = useSearchParams();
  const router = useRouter();
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<{ id: string }>("/users/me") });
  const product = useQuery({
    queryKey: ["product", id],
    queryFn: () => api<Product>(`/catalog/products/${id}`),
  });
  const [date, setDate] = useState<string | null>(sp.get("date"));
  const [pax, setPax] = useState<PassengerForm[]>(() =>
    resizePassengers([], {
      adult: Math.min(Math.max(Number(sp.get("passengers")) || 1, 1), 9),
      child: 0,
      infant: 0,
    }),
  );
  const [units, setUnits] = useState(1);
  const [contactName, setContactName] = useState("");
  const [contactMobile, setContactMobile] = useState("");
  const [errors, setErrors] = useState<Record<number, string>>({});
  const [dateError, setDateError] = useState<string | null>(null);
  // One key per attempt; kept while the same form is retried so a double click books once.
  const attempt = useRef<string | null>(null);

  const book = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api<Booking>("/me/bookings", {
        method: "POST",
        body,
        idempotencyKey: attempt.current ?? undefined,
      }),
    onSuccess: (b) => router.push(`/account/bookings/${b.id}`),
  });

  const self = `/book/${id}?${sp.toString()}`;
  if (isApiError(me.error) && me.error.status === 401)
    return (
      <Card>
        <CardHeader title="برای رزرو وارد شوید" />
        <CardBody>
          <p className="mb-4 text-sm">
            رزرو آنلاین فقط برای کاربران واردشده فعال است تا وضعیت رزرو و پرداخت را در حساب خود
            ببینید.
          </p>
          <Link href={loginHref(self)} className="text-primary underline">
            ورود با شماره موبایل
          </Link>
        </CardBody>
      </Card>
    );
  if (product.isPending || me.isPending) return <Skeleton className="h-60" />;
  if (product.error)
    return <ErrorState message={errorMessage(product.error)} onRetry={() => product.refetch()} />;
  const p = product.data;
  const perUnit = PER_UNIT.has(p.service_type);
  const count = (t: PaxType) => pax.filter((x) => x.pax_type === t).length;
  const setCount = (t: PaxType, n: number) =>
    setPax((cur) =>
      resizePassengers(cur, {
        adult: count("adult"),
        child: count("child"),
        infant: count("infant"),
        [t]: n,
      }),
    );
  const edit = (i: number, patch: Partial<PassengerForm>) =>
    setPax((cur) => cur.map((x, j) => (j === i ? { ...x, ...patch } : x)));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const errs = passengerErrors(pax);
    setErrors(errs);
    setDateError(date ? null : "تاریخ سفر را انتخاب کنید.");
    if (!date || Object.keys(errs).length) return;
    if (count("infant") > count("adult")) {
      setErrors({ 0: "هر نوزاد به یک بزرگسال همراه نیاز دارد." });
      return;
    }
    attempt.current ??= `bk-${crypto.randomUUID()}`;
    book.mutate({
      items: [{ product_id: p.id, service_date: date, units: perUnit ? units : 0 }],
      adults: count("adult"),
      children: count("child"),
      infants: count("infant"),
      passengers: pax.map(passengerPayload),
      // Without a name on the account, the lead passenger is the contact.
      contact_name:
        contactName.trim() || `${pax[0]?.first_name ?? ""} ${pax[0]?.last_name ?? ""}`.trim(),
      contact_mobile: contactMobile.trim() || null,
    });
  };

  return (
    <form onSubmit={submit} className="grid gap-6 lg:grid-cols-[1fr_22rem]" noValidate>
      <div className="flex flex-col gap-6">
        <Card>
          <CardHeader title="مسافران" description={p.title_fa} />
          <CardBody className="flex flex-col gap-5">
            {pax.map((x, i) => (
              <fieldset
                key={i}
                className="border-border grid gap-3 rounded-lg border p-4 sm:grid-cols-2"
              >
                <legend className="px-1 text-sm font-medium">
                  مسافر {toPersianDigits(i + 1)} ({PAX_LABELS[x.pax_type]})
                </legend>
                <Field
                  label="نام"
                  value={x.first_name}
                  onChange={(e) => edit(i, { first_name: e.target.value })}
                />
                <Field
                  label="نام خانوادگی"
                  value={x.last_name}
                  onChange={(e) => edit(i, { last_name: e.target.value })}
                />
                <Select
                  label="نوع مدرک"
                  value={x.document_type}
                  onChange={(e) =>
                    edit(i, { document_type: e.target.value as PassengerForm["document_type"] })
                  }
                  options={[
                    { value: "national_id", label: "کد ملی" },
                    { value: "passport", label: "گذرنامه" },
                  ]}
                />
                <Field
                  label={x.document_type === "national_id" ? "کد ملی" : "شماره گذرنامه"}
                  value={x.document_number}
                  inputMode={x.document_type === "national_id" ? "numeric" : undefined}
                  ltr
                  onChange={(e) => edit(i, { document_number: e.target.value })}
                />
                {x.pax_type !== "adult" ? (
                  <JalaliDatePicker
                    label="تاریخ تولد"
                    value={x.birth_date}
                    onChange={(iso) => edit(i, { birth_date: iso })}
                  />
                ) : null}
                {errors[i] ? (
                  <p role="alert" className="text-danger text-sm sm:col-span-2">
                    {errors[i]}
                  </p>
                ) : null}
              </fieldset>
            ))}
          </CardBody>
        </Card>
        <Card>
          <CardHeader
            title="اطلاعات تماس"
            description="اگر خالی بماند، نام مسافر اول و شماره حساب شما برای پیگیری رزرو استفاده می‌شود."
          />
          <CardBody className="grid gap-3 sm:grid-cols-2">
            <Field
              label="نام تماس‌گیرنده"
              value={contactName}
              onChange={(e) => setContactName(e.target.value)}
            />
            <Field
              label="موبایل"
              value={contactMobile}
              inputMode="tel"
              ltr
              onChange={(e) => setContactMobile(e.target.value)}
            />
          </CardBody>
        </Card>
      </div>

      <div className="flex flex-col gap-6">
        <Card>
          <CardHeader title="جزئیات رزرو" />
          <CardBody className="flex flex-col gap-4">
            <JalaliDatePicker
              label="تاریخ خدمت"
              value={date}
              minISO={today()}
              onChange={setDate}
              error={dateError ?? undefined}
            />
            {perUnit ? (
              <Counter
                label={p.service_type === "hotel" ? "تعداد اتاق" : "تعداد خودرو"}
                value={units}
                min={1}
                onChange={setUnits}
              />
            ) : null}
            <Counter
              label="بزرگسال"
              value={count("adult")}
              min={1}
              onChange={(n) => setCount("adult", n)}
            />
            <Counter
              label="کودک"
              value={count("child")}
              min={0}
              onChange={(n) => setCount("child", n)}
            />
            <Counter
              label="نوزاد"
              value={count("infant")}
              min={0}
              onChange={(n) => setCount("infant", n)}
            />
            <p className="text-fg-muted text-xs">
              قیمت نهایی هنگام ثبت رزرو از روی نرخ‌نامه تأمین‌کننده محاسبه می‌شود.{" "}
              {p.booking_mode === "instant"
                ? "این محصول در صورت وجود ظرفیت فوراً تأیید می‌شود."
                : "این رزرو پس از تأیید تأمین‌کننده قطعی می‌شود."}{" "}
              پرداخت پس از ثبت رزرو انجام می‌شود و پرداخت به‌تنهایی رزرو را قطعی نمی‌کند.
            </p>
            {date ? (
              <p className="text-sm">
                {formatJalaliDate(date)} · {toPersianDigits(pax.length)} مسافر
              </p>
            ) : null}
            <Button type="submit" loading={book.isPending}>
              ثبت رزرو
            </Button>
            {book.error ? <ErrorState message={errorMessage(book.error)} /> : null}
          </CardBody>
        </Card>
      </div>
    </form>
  );
}

export default function BookPage() {
  return (
    <>
      <SiteHeader />
      <main className="mx-auto max-w-6xl px-4 py-10">
        <h1 className="mb-6 text-2xl font-bold">رزرو آنلاین</h1>
        <Suspense fallback={<Skeleton className="h-60" />}>
          <BookForm />
        </Suspense>
      </main>
      <SiteFooter />
    </>
  );
}
