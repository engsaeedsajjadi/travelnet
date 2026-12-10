"use client";

import { formatJalaliDate, formatJalaliDateTime, formatMoney } from "@travelnet/shared";
import {
  Badge,
  BOOKING_STATUS,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  Field,
  PAYMENT_STATUS,
  Select,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { Booking, BookingSummary, Page } from "@/lib/types";

function StatusBadge({ status }: { status: string }) {
  const s = BOOKING_STATUS[status];
  return <Badge tone={s?.tone ?? "neutral"}>{s?.label ?? status}</Badge>;
}

/** Read-only oversight of bookings. Passenger documents stay masked for platform staff. */
export default function AdminBookingsPage() {
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const params = new URLSearchParams({ page_size: "50" });
  if (status) params.set("status", status);
  if (q.trim()) params.set("q", q.trim());
  const list = useQuery({
    queryKey: ["admin", "bookings", status, q],
    queryFn: () => api<Page<BookingSummary>>(`/admin/bookings?${params}`),
  });
  const detail = useQuery({
    queryKey: ["admin", "booking", selected],
    queryFn: () => api<Booking>(`/admin/bookings/${selected}`),
    enabled: !!selected,
  });

  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <Card>
        <CardHeader
          title="رزروها"
          description="فقط مشاهده. تأیید و لغو در اختیار تأمین‌کننده و خریدار است."
        />
        <div className="border-border grid gap-3 border-b p-5 sm:grid-cols-2">
          <Select
            label="وضعیت"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            options={[
              { value: "", label: "همه" },
              ...Object.entries(BOOKING_STATUS).map(([value, s]) => ({ value, label: s.label })),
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
          <EmptyState title="رزروی پیدا نشد" />
        ) : (
          <ul className="divide-border divide-y">
            {list.data.items.map((b) => (
              <li key={b.id}>
                <button
                  type="button"
                  onClick={() => setSelected(b.id)}
                  className="hover:bg-surface-muted flex w-full flex-wrap items-center justify-between gap-2 px-5 py-3 text-start text-sm"
                  aria-pressed={selected === b.id}
                >
                  <span>
                    <span className="ltr inline-block font-medium">{b.reference}</span> ·{" "}
                    {b.title ?? "—"}
                    <span className="text-fg-muted block text-xs">
                      {b.agency?.name_fa ?? "مشتری مستقیم"} ← {b.supplier.name_fa} ·{" "}
                      {b.first_service_date ? formatJalaliDate(b.first_service_date) : ""}
                    </span>
                  </span>
                  <span className="flex items-center gap-2">
                    {formatMoney({ amount: b.total_amount, currency: b.currency })}
                    <StatusBadge status={b.status} />
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card>
        <CardHeader title="جزئیات رزرو" />
        <CardBody>
          {!selected ? (
            <EmptyState title="یک رزرو را انتخاب کنید" />
          ) : detail.isPending ? (
            <Skeleton className="h-40" />
          ) : detail.error ? (
            <ErrorState message={errorMessage(detail.error)} />
          ) : (
            <div className="flex flex-col gap-4 text-sm">
              <div className="flex flex-wrap items-center gap-2">
                <span className="ltr inline-block font-medium">{detail.data.reference}</span>
                <StatusBadge status={detail.data.status} />
                <Badge tone={PAYMENT_STATUS[detail.data.payment_status]?.tone ?? "neutral"}>
                  {PAYMENT_STATUS[detail.data.payment_status]?.label ?? detail.data.payment_status}
                </Badge>
                <span className="text-fg-muted">
                  {detail.data.channel === "b2b" ? "B2B" : "B2C"}
                </span>
              </div>
              <ul className="flex flex-col gap-1">
                {detail.data.items.map((it) => (
                  <li key={it.id}>
                    {it.title} · {formatJalaliDate(it.service_date)} ·{" "}
                    {formatMoney({ amount: it.amount, currency: detail.data.currency })}
                  </li>
                ))}
              </ul>
              <p>
                {detail.data.passengers.length.toLocaleString("fa-IR")} مسافر ·{" "}
                {detail.data.contact_name}
              </p>
              <ol className="border-border flex flex-col gap-2 border-t pt-3">
                {detail.data.events.map((e, i) => (
                  <li key={i} className="flex flex-wrap items-center gap-2">
                    <span className="text-fg-muted">{formatJalaliDateTime(e.created_at)}</span>
                    <StatusBadge status={e.to_status} />
                    {e.note ? <span className="text-fg-muted">— {e.note}</span> : null}
                  </li>
                ))}
              </ol>
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
