"use client";

import { formatJalaliDate, formatJalaliDateTime, formatMoney } from "@travelnet/shared";
import {
  Badge,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  OFFER_STATUS,
  PARTNERSHIP_STATUS,
  RFQ_STATUS,
  SERVICE_LABELS,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { Page, Partnership, Rfq, RfqDetail } from "@/lib/types";

/** Read-only oversight of the marketplace. Platform staff do not negotiate for tenants. */
export default function AdminMarketplacePage() {
  const [selected, setSelected] = useState<string | null>(null);
  const rfqs = useQuery({
    queryKey: ["admin", "rfqs"],
    queryFn: () => api<Page<Rfq>>("/admin/marketplace/rfqs?page_size=50"),
  });
  const partnerships = useQuery({
    queryKey: ["admin", "partnerships"],
    queryFn: () => api<Page<Partnership>>("/admin/marketplace/partnerships?page_size=50"),
  });
  const detail = useQuery({
    queryKey: ["admin", "rfq", selected],
    queryFn: () => api<RfqDetail>(`/admin/marketplace/rfqs/${selected}`),
    enabled: !!selected,
  });

  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <Card>
        <CardHeader
          title="استعلام‌ها"
          description="فقط مشاهده؛ مذاکره در اختیار آژانس و تأمین‌کننده است."
        />
        {rfqs.isPending ? (
          <Skeleton className="m-5 h-32" />
        ) : rfqs.error ? (
          <div className="p-5">
            <ErrorState message={errorMessage(rfqs.error)} onRetry={() => rfqs.refetch()} />
          </div>
        ) : rfqs.data.items.length === 0 ? (
          <EmptyState title="استعلامی ثبت نشده است" />
        ) : (
          <ul className="divide-border divide-y">
            {rfqs.data.items.map((r) => (
              <li key={r.id}>
                <button
                  type="button"
                  onClick={() => setSelected(r.id)}
                  className="hover:bg-surface-muted flex w-full items-center justify-between gap-2 px-5 py-3 text-start"
                >
                  <span>
                    <span className="font-medium">{r.title}</span>
                    <span className="text-fg-muted block text-xs">
                      {r.agency.name_fa} · {SERVICE_LABELS[r.service_type]} ·{" "}
                      {formatJalaliDate(r.start_date)} · {r.offer_count.toLocaleString("fa-IR")}{" "}
                      پیشنهاد
                    </span>
                  </span>
                  <Badge tone={RFQ_STATUS[r.status]?.tone ?? "neutral"}>
                    {RFQ_STATUS[r.status]?.label ?? r.status}
                  </Badge>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card>
        <CardHeader
          title={detail.data ? `پیشنهادهای ${detail.data.reference}` : "جزئیات استعلام"}
        />
        <CardBody>
          {!selected ? (
            <p className="text-fg-muted text-sm">یک استعلام را انتخاب کنید.</p>
          ) : detail.isPending ? (
            <Skeleton className="h-24" />
          ) : detail.error ? (
            <ErrorState message={errorMessage(detail.error)} />
          ) : detail.data.offers.length === 0 ? (
            <p className="text-fg-muted text-sm">پیشنهادی ثبت نشده است.</p>
          ) : (
            <ul className="flex flex-col gap-3 text-sm">
              {detail.data.offers.map((o) => (
                <li key={o.id} className="border-border rounded-md border p-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">{o.supplier.name_fa}</span>
                    <Badge tone={OFFER_STATUS[o.status]?.tone ?? "neutral"}>
                      {OFFER_STATUS[o.status]?.label ?? o.status}
                    </Badge>
                  </div>
                  <p>
                    {formatMoney({ amount: o.current_amount, currency: o.currency })} · دور{" "}
                    {o.rounds.toLocaleString("fa-IR")} · اعتبار تا{" "}
                    {formatJalaliDateTime(o.valid_until)}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="همکاری‌های آژانس و تأمین‌کننده" />
        {partnerships.isPending ? (
          <Skeleton className="m-5 h-24" />
        ) : partnerships.error ? (
          <div className="p-5">
            <ErrorState message={errorMessage(partnerships.error)} />
          </div>
        ) : partnerships.data.items.length === 0 ? (
          <EmptyState title="همکاری‌ای ثبت نشده است" />
        ) : (
          <ul className="divide-border divide-y text-sm">
            {partnerships.data.items.map((p) => (
              <li key={p.id} className="flex items-center justify-between gap-2 px-5 py-3">
                <span>
                  {p.agency.name_fa} ↔ {p.supplier.name_fa}
                  <span className="text-fg-muted block text-xs">
                    کمیسیون {(p.commission_bps / 100).toLocaleString("fa-IR")}٪
                  </span>
                </span>
                <Badge tone={PARTNERSHIP_STATUS[p.status]?.tone ?? "neutral"}>
                  {PARTNERSHIP_STATUS[p.status]?.label ?? p.status}
                </Badge>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
