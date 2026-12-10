"use client";

import type { Schemas } from "@travelnet/contracts";
import { formatJalaliDate, formatMoney } from "@travelnet/shared";
import {
  Badge,
  BOOKING_STATUS,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  PAYMENT_STATUS,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { AccountShell } from "@/components/account-shell";

type Row = Schemas["BookingSummaryOut"];

function List() {
  const q = useQuery({
    queryKey: ["my-bookings"],
    queryFn: () => api<{ items: Row[]; total: number }>("/me/bookings?page_size=50"),
  });
  return (
    <Card>
      <CardHeader title="رزروهای من" />
      {q.isPending ? (
        <Skeleton className="m-5 h-32" />
      ) : q.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />
        </div>
      ) : q.data.items.length === 0 ? (
        <EmptyState title="هنوز رزروی ثبت نکرده‌اید" />
      ) : (
        <ul className="divide-border divide-y text-sm">
          {q.data.items.map((b) => {
            const st = BOOKING_STATUS[b.status];
            const pay = PAYMENT_STATUS[b.payment_status];
            return (
              <li key={b.id}>
                <Link
                  href={`/account/bookings/${b.id}`}
                  className="hover:bg-surface-muted flex flex-wrap items-center justify-between gap-2 px-5 py-3"
                >
                  <span>
                    <span className="font-medium">{b.title}</span>
                    <span className="text-fg-muted block text-xs">
                      <span className="ltr inline-block">{b.reference}</span>
                      {b.first_service_date ? ` · ${formatJalaliDate(b.first_service_date)}` : ""}
                      {` · ${b.supplier.name_fa}`}
                    </span>
                  </span>
                  <span className="flex flex-wrap items-center gap-2">
                    {formatMoney({ amount: b.total_amount, currency: b.currency })}
                    {st ? <Badge tone={st.tone}>{st.label}</Badge> : null}
                    {pay ? <Badge tone={pay.tone}>{pay.label}</Badge> : null}
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

export default function MyBookingsPage() {
  return (
    <AccountShell>
      <List />
    </AccountShell>
  );
}
