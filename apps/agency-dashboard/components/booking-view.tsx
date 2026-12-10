"use client";

import { formatJalaliDate, formatJalaliDateTime, formatMoney } from "@travelnet/shared";
import {
  Badge,
  BOOKING_STATUS,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  PAYMENT_STATUS,
  SERVICE_LABELS,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type ReactNode } from "react";
import { PAX_LABELS, SIDE_LABELS, type PaxType } from "@/lib/booking";
import type { Booking, BookingSummary, Page, PassengerDocument } from "@/lib/types";

export function BookingStatusBadge({ status }: { status: string }) {
  const s = BOOKING_STATUS[status];
  return <Badge tone={s?.tone ?? "neutral"}>{s?.label ?? status}</Badge>;
}

/** Bookings table shared by the agency and supplier panels. */
export function BookingTable({
  data,
  hrefFor,
  counterparty,
}: {
  data: Page<BookingSummary>;
  hrefFor: (id: string) => string;
  counterparty: "agency" | "supplier";
}) {
  if (data.items.length === 0) {
    return <EmptyState title="رزروی پیدا نشد" />;
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="bg-surface-muted text-fg-muted">
          <tr>
            <th className="px-5 py-3 text-start font-medium">کد رزرو</th>
            <th className="px-5 py-3 text-start font-medium">خدمت</th>
            <th className="px-5 py-3 text-start font-medium">
              {counterparty === "supplier" ? "تأمین‌کننده" : "آژانس / مشتری"}
            </th>
            <th className="px-5 py-3 text-start font-medium">تاریخ خدمت</th>
            <th className="px-5 py-3 text-start font-medium">مبلغ</th>
            <th className="px-5 py-3 text-start font-medium">وضعیت</th>
          </tr>
        </thead>
        <tbody className="divide-border divide-y">
          {data.items.map((b) => (
            <tr key={b.id}>
              <td className="px-5 py-3">
                <Link href={hrefFor(b.id)} className="text-primary ltr inline-block font-medium">
                  {b.reference}
                </Link>
              </td>
              <td className="px-5 py-3">
                {b.title ?? "—"}
                <span className="text-fg-muted block text-xs">
                  {b.passengers.toLocaleString("fa-IR")} مسافر · {b.contact_name}
                </span>
              </td>
              <td className="px-5 py-3">
                {counterparty === "supplier"
                  ? b.supplier.name_fa
                  : (b.agency?.name_fa ?? "مشتری مستقیم")}
              </td>
              <td className="px-5 py-3">
                {b.first_service_date ? formatJalaliDate(b.first_service_date) : "—"}
              </td>
              <td className="px-5 py-3">
                {formatMoney({ amount: b.total_amount, currency: b.currency })}
              </td>
              <td className="px-5 py-3">
                <BookingStatusBadge status={b.status} />
                {b.status === "pending_supplier" && b.hold_expires_at ? (
                  <span className="text-fg-muted block text-xs">
                    مهلت تا {formatJalaliDateTime(b.hold_expires_at)}
                  </span>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function DocumentReveal({
  path,
  scope,
  last4,
}: {
  path: string;
  scope: "agency" | "supplier";
  last4: string;
}) {
  const [doc, setDoc] = useState<PassengerDocument | null>(null);
  const reveal = useMutation({
    mutationFn: () =>
      api<PassengerDocument>(path, scope === "agency" ? { agency: true } : { supplier: true }),
    onSuccess: setDoc,
  });
  if (doc) return <span className="ltr inline-block font-mono">{doc.document_number}</span>;
  return (
    <span className="inline-flex items-center gap-2">
      <span className="ltr inline-block font-mono">••••{last4}</span>
      <Button
        size="sm"
        variant="ghost"
        loading={reveal.isPending}
        onClick={() => reveal.mutate()}
        title="هر بار نمایش شماره کامل در گزارش امنیتی ثبت می‌شود"
      >
        نمایش کامل
      </Button>
      {reveal.error ? (
        <span className="text-danger text-xs">{errorMessage(reveal.error)}</span>
      ) : null}
    </span>
  );
}

/** Full booking view. `actions` is rendered under the summary for the viewer's side. */
export function BookingDetail({
  booking: b,
  scope,
  documentBase,
  actions,
}: {
  booking: Booking;
  scope: "agency" | "supplier";
  /** API path prefix for passenger documents, e.g. /agencies/current/bookings/{id} */
  documentBase: string;
  actions?: ReactNode;
}) {
  const pay = PAYMENT_STATUS[b.payment_status];
  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader
          title={
            <span className="flex flex-wrap items-center gap-3">
              رزرو <span className="ltr inline-block">{b.reference}</span>
              <BookingStatusBadge status={b.status} />
              <Badge tone={pay?.tone ?? "neutral"}>{pay?.label ?? b.payment_status}</Badge>
            </span>
          }
          description={
            b.status === "pending_supplier"
              ? `این رزرو هنوز قطعی نیست و منتظر تأیید تأمین‌کننده است${
                  b.hold_expires_at ? ` (مهلت تا ${formatJalaliDateTime(b.hold_expires_at)})` : ""
                }. ظرفیت تا آن زمان برای شما نگه داشته می‌شود.`
              : b.status === "confirmed"
                ? b.confirmation_source === "allotment"
                  ? "از ظرفیت تخصیص‌یافته تأمین‌کننده در تراول‌نت تأیید شد."
                  : "تأمین‌کننده این رزرو را تأیید کرده است."
                : undefined
          }
        />
        <CardBody>
          <dl className="grid gap-4 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-fg-muted">مبلغ کل</dt>
              <dd className="font-medium">
                {formatMoney({ amount: b.total_amount, currency: b.currency })}
              </dd>
            </div>
            <div>
              <dt className="text-fg-muted">{scope === "supplier" ? "خریدار" : "تأمین‌کننده"}</dt>
              <dd>
                {scope === "supplier" ? (b.agency?.name_fa ?? "مشتری مستقیم") : b.supplier.name_fa}
              </dd>
            </div>
            <div>
              <dt className="text-fg-muted">مسافران</dt>
              <dd>
                {b.adults.toLocaleString("fa-IR")} بزرگسال
                {b.children ? ` · ${b.children.toLocaleString("fa-IR")} کودک` : ""}
                {b.infants ? ` · ${b.infants.toLocaleString("fa-IR")} نوزاد` : ""}
              </dd>
            </div>
            <div>
              <dt className="text-fg-muted">تماس</dt>
              <dd>
                {b.contact_name} · <span className="ltr inline-block">{b.contact_mobile}</span>
              </dd>
            </div>
            <div>
              <dt className="text-fg-muted">ثبت</dt>
              <dd>{formatJalaliDateTime(b.created_at)}</dd>
            </div>
            {b.paid_amount > 0 ? (
              <div>
                <dt className="text-fg-muted">پرداخت‌شده</dt>
                <dd>
                  {formatMoney({ amount: b.paid_amount, currency: b.currency })}
                  {b.payment_method === "wallet" ? " (کیف پول)" : " (درگاه)"}
                </dd>
              </div>
            ) : null}
            {b.refunded_amount > 0 ? (
              <div>
                <dt className="text-fg-muted">بازگشت داده‌شده</dt>
                <dd>{formatMoney({ amount: b.refunded_amount, currency: b.currency })}</dd>
              </div>
            ) : null}
            {scope === "agency" && b.agency_commission ? (
              <div>
                <dt className="text-fg-muted">کمیسیون همکاری آژانس</dt>
                <dd>{formatMoney({ amount: b.agency_commission, currency: b.currency })}</dd>
              </div>
            ) : null}
            {b.supplier_reference ? (
              <div>
                <dt className="text-fg-muted">کد تأیید تأمین‌کننده</dt>
                <dd className="ltr inline-block">{b.supplier_reference}</dd>
              </div>
            ) : null}
            {b.cancellation_penalty !== null && b.cancellation_penalty !== undefined ? (
              <div>
                <dt className="text-fg-muted">جریمه لغو / مبلغ قابل استرداد</dt>
                <dd>
                  {formatMoney({ amount: b.cancellation_penalty, currency: b.currency })} /{" "}
                  {formatMoney({ amount: b.refund_due ?? 0, currency: b.currency })}
                </dd>
              </div>
            ) : null}
            {b.status_reason ? (
              <div className="sm:col-span-3">
                <dt className="text-fg-muted">علت</dt>
                <dd>{b.status_reason}</dd>
              </div>
            ) : null}
            {b.notes ? (
              <div className="sm:col-span-3">
                <dt className="text-fg-muted">توضیحات</dt>
                <dd className="whitespace-pre-line">{b.notes}</dd>
              </div>
            ) : null}
          </dl>
          {actions ? <div className="mt-5">{actions}</div> : null}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="خدمات" />
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-surface-muted text-fg-muted">
              <tr>
                <th className="px-5 py-3 text-start font-medium">عنوان</th>
                <th className="px-5 py-3 text-start font-medium">تاریخ</th>
                <th className="px-5 py-3 text-start font-medium">واحد</th>
                <th className="px-5 py-3 text-start font-medium">قوانین لغو</th>
                <th className="px-5 py-3 text-start font-medium">مبلغ</th>
              </tr>
            </thead>
            <tbody className="divide-border divide-y">
              {b.items.map((it) => (
                <tr key={it.id}>
                  <td className="px-5 py-3">
                    {it.title}
                    <span className="text-fg-muted block text-xs">
                      {SERVICE_LABELS[it.service_type] ?? it.service_type}
                    </span>
                  </td>
                  <td className="px-5 py-3">{formatJalaliDate(it.service_date)}</td>
                  <td className="px-5 py-3">
                    {it.units ? `${it.units.toLocaleString("fa-IR")} × ${it.unit_code ?? ""}` : "—"}
                  </td>
                  <td className="px-5 py-3 text-xs">
                    {!it.refundable
                      ? "غیرقابل استرداد"
                      : it.cancellation_rules.length === 0
                        ? "بدون جریمه"
                        : it.cancellation_rules
                            .map(
                              (r) =>
                                `${Number(r.hours_before).toLocaleString("fa-IR")} ساعت مانده: ${(
                                  Number(r.penalty_bps) / 100
                                ).toLocaleString("fa-IR")}٪`,
                            )
                            .join(" · ")}
                  </td>
                  <td className="px-5 py-3">
                    {formatMoney({ amount: it.amount, currency: b.currency })}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card>
        <CardHeader
          title="مسافران"
          description="شماره مدرک به‌صورت رمزنگاری‌شده نگهداری می‌شود؛ هر بار نمایش کامل آن در گزارش امنیتی ثبت می‌شود."
        />
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-surface-muted text-fg-muted">
              <tr>
                <th className="px-5 py-3 text-start font-medium">نام</th>
                <th className="px-5 py-3 text-start font-medium">نوع</th>
                <th className="px-5 py-3 text-start font-medium">مدرک</th>
                <th className="px-5 py-3 text-start font-medium">تاریخ تولد</th>
              </tr>
            </thead>
            <tbody className="divide-border divide-y">
              {b.passengers.map((p) => (
                <tr key={p.id}>
                  <td className="px-5 py-3">
                    {p.first_name} {p.last_name}
                    {p.first_name_en ? (
                      <span className="text-fg-muted ltr block text-xs">
                        {p.first_name_en} {p.last_name_en}
                      </span>
                    ) : null}
                  </td>
                  <td className="px-5 py-3">{PAX_LABELS[p.pax_type as PaxType] ?? p.pax_type}</td>
                  <td className="px-5 py-3">
                    <span className="text-fg-muted text-xs">
                      {p.document_type === "passport" ? "گذرنامه" : "کد ملی"}
                    </span>{" "}
                    <DocumentReveal
                      last4={p.document_last4}
                      path={`${documentBase}/passengers/${p.id}/document`}
                      scope={scope}
                    />
                  </td>
                  <td className="px-5 py-3">
                    {p.birth_date ? formatJalaliDate(p.birth_date) : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card>
        <CardHeader title="تاریخچه" />
        <CardBody>
          <ol className="flex flex-col gap-3 text-sm">
            {b.events.map((e, i) => (
              <li key={i} className="flex flex-wrap items-center gap-2">
                <span className="text-fg-muted">{formatJalaliDateTime(e.created_at)}</span>
                <BookingStatusBadge status={e.to_status} />
                <span>توسط {SIDE_LABELS[e.actor_side] ?? e.actor_side}</span>
                {e.note ? <span className="text-fg-muted">— {e.note}</span> : null}
              </li>
            ))}
          </ol>
        </CardBody>
      </Card>
    </div>
  );
}

export function BookingLoading({ error, retry }: { error: unknown; retry: () => void }) {
  return error ? (
    <ErrorState message={errorMessage(error)} onRetry={retry} />
  ) : (
    <Skeleton className="h-64" />
  );
}
