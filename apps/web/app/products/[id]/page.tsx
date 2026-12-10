import {
  formatJalaliDate,
  formatJalaliDateTime,
  formatMoney,
  toPersianDigits,
} from "@travelnet/shared";
import {
  Badge,
  buttonVariants,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  SERVICE_LABELS,
} from "@travelnet/ui";
import Link from "next/link";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { SiteFooter, SiteHeader } from "@/components/site-header";
import { catalogGet, type Product, type Quote } from "@/lib/catalog";

export const metadata: Metadata = { title: "جزئیات محصول" };

type Params = Promise<{ id: string }>;
type SP = Promise<Record<string, string | string[] | undefined>>;
const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";

const PAX: Record<string, string> = {
  adult: "بزرگسال",
  child: "کودک",
  infant: "نوزاد",
  unit: "واحد",
};

function detailLines(p: Product): string[] {
  const d = (p.details ?? {}) as Record<string, unknown>;
  const out: string[] = [];
  if (d.star_rating) out.push(`${toPersianDigits(String(d.star_rating))} ستاره`);
  if (d.address) out.push(String(d.address));
  if (d.airline_code) out.push(`پرواز ${String(d.airline_code)} ${String(d.flight_number)}`);
  if (d.origin_iata) out.push(`${String(d.origin_iata)} ← ${String(d.destination_iata)}`);
  if (d.operator_name) out.push(String(d.operator_name));
  if (d.departure_at) out.push(`حرکت: ${formatJalaliDateTime(String(d.departure_at))}`);
  if (d.start_date)
    out.push(
      `از ${formatJalaliDate(String(d.start_date))} تا ${formatJalaliDate(String(d.end_date))}`,
    );
  if (d.vehicle_type)
    out.push(`${String(d.vehicle_type)} · تا ${toPersianDigits(String(d.max_passengers))} نفر`);
  return out;
}

export default async function ProductPage({
  params,
  searchParams,
}: {
  params: Params;
  searchParams: SP;
}) {
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/i.test(id)) notFound();
  const sp = await searchParams;
  const res = await catalogGet<Product>(`/catalog/products/${id}`);
  if (!res.ok) notFound();
  const p = res.data;
  const date = one(sp.date);
  const pax = Math.min(Math.max(Number(one(sp.passengers)) || 1, 1), 9);
  const paxType = p.service_type === "transfer" ? "units" : "adults";
  const quote = /^\d{4}-\d{2}-\d{2}$/.test(date)
    ? await catalogGet<Quote>(
        `/catalog/products/${id}/quote?service_date=${date}&${paxType}=${pax}`,
      )
    : null;

  return (
    <>
      <SiteHeader />
      <main className="mx-auto grid max-w-6xl gap-6 px-4 py-10 lg:grid-cols-[1fr_22rem]">
        <Card>
          <CardHeader
            title={p.title_fa}
            description={p.supplier.name_fa}
            action={<Badge tone="info">{SERVICE_LABELS[p.service_type]}</Badge>}
          />
          <CardBody className="flex flex-col gap-3 text-sm">
            {detailLines(p).map((l) => (
              <p key={l}>{l}</p>
            ))}
            {p.description ? (
              <p className="text-fg-muted whitespace-pre-line">{p.description}</p>
            ) : null}
            <p className="text-fg-muted text-xs">
              {p.booking_mode === "instant" ? "تأیید آنی" : "رزرو پس از تأیید تأمین‌کننده"} ·{" "}
              {p.refundable ? "قابل استرداد" : "غیرقابل استرداد"}
            </p>
            {p.cancellation_rules.length ? (
              <div>
                <p className="font-medium">قوانین کنسلی</p>
                <ul className="text-fg-muted list-inside list-disc">
                  {p.cancellation_rules.map((r, i) => (
                    <li key={i}>
                      کمتر از {toPersianDigits(String(r.hours_before))} ساعت مانده:{" "}
                      {toPersianDigits(String(Number(r.penalty_bps) / 100))}٪ جریمه
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}
          </CardBody>
        </Card>
        <Card>
          <CardHeader
            title="قیمت"
            description={
              date ? `برای ${formatJalaliDate(date)} · ${toPersianDigits(pax)} نفر` : undefined
            }
          />
          <div className="px-5 pt-4">
            <Link
              href={`/book/${p.id}?${new URLSearchParams({ ...(date ? { date } : {}), passengers: String(pax) }).toString()}`}
              className={buttonVariants({ className: "w-full" })}
            >
              رزرو آنلاین
            </Link>
          </div>
          {!quote ? (
            <EmptyState title="تاریخ سفر را از صفحه جستجو انتخاب کنید" />
          ) : !quote.ok ? (
            <EmptyState title="برای این تاریخ قیمتی ثبت نشده است" />
          ) : (
            <CardBody className="flex flex-col gap-2 text-sm">
              {quote.data.lines.map((l) => (
                <p key={l.passenger_type} className="flex justify-between">
                  <span>
                    {toPersianDigits(l.quantity)} × {PAX[l.passenger_type]}
                  </span>
                  <span>{formatMoney({ amount: l.amount, currency: quote.data.currency })}</span>
                </p>
              ))}
              <p className="border-border flex justify-between border-t pt-2 font-bold">
                <span>جمع</span>
                <span>
                  {formatMoney({ amount: quote.data.total, currency: quote.data.currency })}
                </span>
              </p>
              <p className="text-fg-muted text-xs">
                این قیمت تخمینی است؛ مبلغ نهایی هنگام ثبت رزرو از نرخ‌نامه تأمین‌کننده محاسبه
                می‌شود.
              </p>
            </CardBody>
          )}
        </Card>
      </main>
      <SiteFooter />
    </>
  );
}
