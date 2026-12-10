"use client";

import { BOOKING_STATUS, Card, CardHeader, Field, Select } from "@travelnet/ui";
import { api } from "@travelnet/ui/app";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { BookingLoading, BookingTable } from "@/components/booking-view";
import type { BookingSummary, Page } from "@/lib/types";

export default function AgencyBookingsPage() {
  const [status, setStatus] = useState("");
  const [q, setQ] = useState("");
  const params = new URLSearchParams({ page_size: "50" });
  if (status) params.set("status", status);
  if (q.trim()) params.set("q", q.trim());
  const list = useQuery({
    queryKey: ["bookings", status, q],
    queryFn: () =>
      api<Page<BookingSummary>>(`/agencies/current/bookings?${params}`, { agency: true }),
    refetchInterval: 30_000,
  });
  return (
    <Card>
      <CardHeader
        title="رزروها"
        description="رزروهای آژانس شما. رزرو «در انتظار تأیید» هنوز قطعی نیست. پرداخت در این مرحله انجام نمی‌شود و پرداخت هرگز به‌تنهایی رزرو را قطعی نمی‌کند."
        action={
          <Link href="/marketplace" className="text-primary text-sm font-medium">
            رزرو جدید از بازارگاه
          </Link>
        }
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
        <Field
          label="جستجو (کد رزرو یا نام تماس)"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </div>
      {list.data ? (
        <BookingTable
          data={list.data}
          hrefFor={(id) => `/bookings/${id}`}
          counterparty="supplier"
        />
      ) : (
        <div className="p-5">
          <BookingLoading error={list.error} retry={() => list.refetch()} />
        </div>
      )}
    </Card>
  );
}
