import { Card, EmptyState, buttonVariants } from "@travelnet/ui";
import { formatJalaliDate, toPersianDigits } from "@travelnet/shared";
import type { Metadata } from "next";
import Link from "next/link";
import { SERVICES } from "@/components/services";
import { SiteFooter, SiteHeader } from "@/components/site-header";

export const metadata: Metadata = { title: "نتایج جستجو" };

type SP = Promise<Record<string, string | string[] | undefined>>;

const one = (v: string | string[] | undefined) => (Array.isArray(v) ? v[0] : v) ?? "";

export default async function SearchPage({ searchParams }: { searchParams: SP }) {
  const sp = await searchParams;
  const service = SERVICES.find((s) => s.key === one(sp.service)) ?? SERVICES[0];
  const date = one(sp.date);
  const validDate = /^\d{4}-\d{2}-\d{2}$/.test(date);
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
        <Card className="mt-6">
          {/* Search is served only by verified provider adapters. Until a provider is connected
              for this service, we show an honest empty state instead of placeholder results. */}
          <EmptyState
            title="فعلاً نتیجه‌ای برای نمایش وجود ندارد"
            description="هنوز هیچ تامین‌کننده‌ای برای این نوع خدمت به تراول‌نت متصل نشده است. به‌محض اتصال تامین‌کنندگان مجاز، نتایج واقعی و قیمت‌های تاییدشده اینجا نمایش داده می‌شوند."
          />
        </Card>
      </main>
      <SiteFooter />
    </>
  );
}
