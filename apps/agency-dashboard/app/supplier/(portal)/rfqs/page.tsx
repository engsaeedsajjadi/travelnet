"use client";

import { formatJalaliDate, formatJalaliDateTime, formatMoney } from "@travelnet/shared";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  OFFER_STATUS,
  SERVICE_LABELS,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { paxSummary } from "@/lib/marketplace";
import type { Page, SupplierRfq } from "@/lib/types";
import { useCurrentSupplier } from "@/lib/use-supplier";

export default function SupplierRfqsPage() {
  const supplier = useCurrentSupplier();
  const [scope, setScope] = useState<"open" | "mine">("open");
  const verified = supplier.data?.status === "verified";
  const list = useQuery({
    queryKey: ["supplier", "rfqs", scope],
    queryFn: () =>
      api<Page<SupplierRfq>>(`/suppliers/current/rfqs?scope=${scope}&page_size=50`, {
        supplier: true,
      }),
    enabled: verified,
  });

  if (!verified)
    return (
      <Card>
        <EmptyState title="دریافت استعلام پس از احراز تأمین‌کننده فعال می‌شود" />
      </Card>
    );

  return (
    <Card>
      <CardHeader
        title="استعلام‌های آژانس‌ها"
        description="استعلام‌هایی که با خدمات شما یا همکاری‌هایتان مطابقت دارند."
        action={
          <div className="flex gap-1" role="tablist">
            {(
              [
                ["open", "باز"],
                ["mine", "پیشنهادهای من"],
              ] as const
            ).map(([v, label]) => (
              <Button
                key={v}
                size="sm"
                role="tab"
                aria-selected={scope === v}
                variant={scope === v ? "primary" : "ghost"}
                onClick={() => setScope(v)}
              >
                {label}
              </Button>
            ))}
          </div>
        }
      />
      {list.isPending ? (
        <Skeleton className="m-5 h-32" />
      ) : list.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />
        </div>
      ) : list.data.items.length === 0 ? (
        <EmptyState
          title={scope === "open" ? "استعلام بازی برای شما نیست" : "هنوز پیشنهادی نداده‌اید"}
        />
      ) : (
        <ul className="divide-border divide-y">
          {list.data.items.map((r) => {
            const my = r.my_offer ? OFFER_STATUS[r.my_offer.status] : null;
            return (
              <li
                key={r.id}
                className="flex flex-wrap items-center justify-between gap-2 px-5 py-4"
              >
                <div>
                  <Link href={`/supplier/rfqs/${r.id}`} className="font-medium hover:underline">
                    {r.title}
                  </Link>
                  <p className="text-fg-muted text-sm">
                    {r.agency.name_fa} · {SERVICE_LABELS[r.service_type]} ·{" "}
                    {formatJalaliDate(r.start_date)} · {paxSummary(r)}
                  </p>
                  <p className="text-fg-muted text-xs">
                    مهلت: {formatJalaliDateTime(r.expires_at)}
                    {r.budget_amount
                      ? ` · بودجه ${formatMoney({ amount: r.budget_amount, currency: r.currency })}`
                      : ""}
                  </p>
                </div>
                {my ? (
                  <Badge tone={my.tone}>{my.label}</Badge>
                ) : (
                  <Badge tone="info">بدون پیشنهاد</Badge>
                )}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
