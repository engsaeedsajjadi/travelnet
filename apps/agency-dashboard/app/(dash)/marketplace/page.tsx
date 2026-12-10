"use client";

import { formatJalaliDate } from "@travelnet/shared";
import {
  Badge,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  Field,
  SERVICE_LABELS,
  Select,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import type { Page, Product } from "@/lib/types";
import { useCurrentAgency } from "@/lib/use-agency";

const VISIBILITY: Record<string, { label: string; tone: "neutral" | "info" | "success" }> = {
  public: { label: "عمومی", tone: "neutral" },
  b2b: { label: "ویژه آژانس‌ها", tone: "info" },
  private: { label: "ویژه همکاران", tone: "success" },
};

export default function MarketplacePage() {
  const agency = useCurrentAgency();
  const [service, setService] = useState("");
  const [q, setQ] = useState("");
  const params = new URLSearchParams({ page_size: "50" });
  if (service) params.set("service_type", service);
  if (q.trim()) params.set("q", q.trim());
  const verified = agency.data?.status === "verified";
  const list = useQuery({
    queryKey: ["marketplace", "products", service, q],
    queryFn: () => api<Page<Product>>(`/marketplace/products?${params}`, { agency: true }),
    enabled: verified,
  });

  if (!verified) {
    return (
      <Card>
        <EmptyState
          title="بازارگاه پس از احراز آژانس فعال می‌شود"
          description="مدارک آژانس را از بخش پروفایل ارسال کنید تا کارشناسان تراول‌نت آن را بررسی کنند."
        />
      </Card>
    );
  }

  return (
    <Card>
      <CardHeader
        title="بازارگاه B2B"
        description="محصولات منتشرشده‌ای که آژانس شما می‌تواند بفروشد. قیمت نمایش‌داده‌شده نهایی نیست و هنگام رزرو دوباره محاسبه می‌شود."
      />
      <div className="border-border grid gap-3 border-b p-5 sm:grid-cols-2">
        <Select
          label="نوع خدمت"
          value={service}
          onChange={(e) => setService(e.target.value)}
          options={[
            { value: "", label: "همه" },
            ...Object.entries(SERVICE_LABELS).map(([value, label]) => ({ value, label })),
          ]}
        />
        <Field label="جستجو" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {list.isPending ? (
        <Skeleton className="m-5 h-32" />
      ) : list.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />
        </div>
      ) : list.data.items.length === 0 ? (
        <EmptyState
          title="محصولی پیدا نشد"
          description="محصولات ویژه همکاران پس از فعال شدن همکاری با تأمین‌کننده نمایش داده می‌شوند."
        />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-surface-muted text-fg-muted">
              <tr>
                <th className="px-5 py-3 text-start font-medium">عنوان</th>
                <th className="px-5 py-3 text-start font-medium">نوع</th>
                <th className="px-5 py-3 text-start font-medium">تأمین‌کننده</th>
                <th className="px-5 py-3 text-start font-medium">اعتبار</th>
                <th className="px-5 py-3 text-start font-medium">دسترسی</th>
                <th className="px-5 py-3 text-start font-medium">
                  <span className="sr-only">رزرو</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-border divide-y">
              {list.data.items.map((p) => (
                <tr key={p.id}>
                  <td className="px-5 py-3 font-medium">{p.title_fa}</td>
                  <td className="px-5 py-3">{SERVICE_LABELS[p.service_type]}</td>
                  <td className="px-5 py-3">{p.supplier.name_fa}</td>
                  <td className="px-5 py-3">
                    {formatJalaliDate(p.valid_from)}
                    {p.valid_to ? ` تا ${formatJalaliDate(p.valid_to)}` : ""}
                  </td>
                  <td className="px-5 py-3">
                    <Badge tone={VISIBILITY[p.visibility]?.tone ?? "neutral"}>
                      {VISIBILITY[p.visibility]?.label ?? p.visibility}
                    </Badge>
                  </td>
                  <td className="px-5 py-3">
                    <Link
                      href={`/bookings/new?product=${p.id}`}
                      className="text-primary font-medium"
                    >
                      رزرو
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
