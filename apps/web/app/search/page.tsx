import { Badge, Card, EmptyState, ErrorState, SERVICE_LABELS, buttonVariants } from "@travelnet/ui";
import { formatJalaliDate, toPersianDigits } from "@travelnet/shared";
import type { Metadata } from "next";
import Link from "next/link";
import { SERVICES } from "@/components/services";
import { SiteFooter, SiteHeader } from "@/components/site-header";
import { searchCatalog } from "@/lib/catalog";

export const metadata: Metadata = { title: "نتایج جستجو" };

type SP = Promise<Record<string, string | string[] | undefined>>;

const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";

export default async function SearchPage({ searchParams }: { searchParams: SP }) {
  const sp = await searchParams;
  const service = SERVICES.find((s) => s.key === one(sp.service)) ?? SERVICES[0];
  const date = one(sp.date);
  const validDate = /^\d{4}-\d{2}-\d{2}$/.test(date);
  const result = await searchCatalog({
    service: service.key,
    origin: one(sp.origin),
    destination: one(sp.destination),
    date,
  });
  const detailQuery = new URLSearchParams({
    ...(validDate ? { date } : {}),
    passengers: one(sp.passengers) || "1",
  }).toString();
  return (
    <>
      <SiteHeader />
      <main className="mx-auto max-w-6xl px-4 py-10">
        <Card className="flex flex-wrap items-center gap-x-6 gap-y-2 p-5 text-sm">
          <span className="flex items-center gap-2 font-bold">
            <service.icon className="text-accent size-4" aria-hidden />
            {service.label}
          </span>
          {one(sp.origin) ? <span>از {one(sp.origin)}</span> : null}
          {one(sp.destination) ? <span>به {one(sp.destination)}</span> : null}
          {validDate ? <span>{formatJalaliDate(date)}</span> : null}
          {one(sp.passengers) ? <span>{toPersianDigits(one(sp.passengers))} نفر</span> : null}
          <Link
            href="/"
            className={buttonVariants({ variant: "outline", size: "sm", className: "ms-auto" })}
          >
            تغییر جستجو
          </Link>
        </Card>
        {!result.ok ? (
          <div className="mt-6">
            <ErrorState message="در حال حاضر امکان جستجو وجود ندارد. کمی بعد دوباره تلاش کنید." />
          </div>
        ) : result.data.items.length === 0 ? (
          <Card className="mt-6">
            {/* Only published products from verified suppliers with an active contract are
                listed; we never show placeholder results. */}
            <EmptyState
              title="نتیجه‌ای پیدا نشد"
              description="برای این جستجو هنوز محصول منتشرشده‌ای از تأمین‌کنندگان احرازشده وجود ندارد. مقصد یا تاریخ دیگری را امتحان کنید."
            />
          </Card>
        ) : (
          <ul className="mt-6 grid gap-4 md:grid-cols-2">
            {result.data.items.map((p) => (
              <li key={p.id}>
                <Link
                  href={`/products/${p.id}?${detailQuery}`}
                  className="border-border bg-surface shadow-card hover:border-accent flex h-full flex-col gap-2 rounded-lg border p-5 transition-colors"
                >
                  <span className="flex items-center justify-between gap-2">
                    <span className="font-bold">{p.title_fa}</span>
                    <Badge tone="info">{SERVICE_LABELS[p.service_type]}</Badge>
                  </span>
                  <span className="text-fg-muted text-sm">{p.supplier.name_fa}</span>
                  <span className="text-fg-muted text-xs">
                    {p.booking_mode === "instant" ? "تأیید آنی" : "نیازمند تأیید تأمین‌کننده"} ·{" "}
                    {p.refundable ? "قابل استرداد" : "غیرقابل استرداد"}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </main>
      <SiteFooter />
    </>
  );
}
