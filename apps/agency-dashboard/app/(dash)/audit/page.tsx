"use client";

import { formatJalaliDateTime, toPersianDigits } from "@travelnet/shared";
import { Button, Card, CardHeader, EmptyState, ErrorState, Skeleton } from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { AuditLog, Page } from "@/lib/types";

export default function AuditPage() {
  const [page, setPage] = useState(1);
  const q = useQuery({
    queryKey: ["audit", page],
    queryFn: () =>
      api<Page<AuditLog>>(`/agencies/current/audit-logs?page=${page}&page_size=25`, {
        agency: true,
      }),
    placeholderData: keepPreviousData,
  });
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1;
  return (
    <Card>
      <CardHeader title="گزارش فعالیت‌ها" description="ثبت تغییرناپذیر رویدادهای مهم آژانس." />
      {q.isPending ? (
        <div className="p-5">
          <Skeleton className="h-40" />
        </div>
      ) : q.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(q.error)} />
        </div>
      ) : q.data.items.length === 0 ? (
        <EmptyState title="رویدادی ثبت نشده است" />
      ) : (
        <>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-surface-muted text-fg-muted">
                <tr>
                  <th className="px-5 py-3 text-start font-medium">زمان</th>
                  <th className="px-5 py-3 text-start font-medium">رویداد</th>
                  <th className="px-5 py-3 text-start font-medium">موضوع</th>
                </tr>
              </thead>
              <tbody className="divide-border divide-y">
                {q.data.items.map((r) => (
                  <tr key={r.id}>
                    <td className="px-5 py-3 whitespace-nowrap">
                      {formatJalaliDateTime(r.created_at)}
                    </td>
                    <td className="ltr px-5 py-3 text-start font-mono text-xs">{r.action}</td>
                    <td className="ltr text-fg-muted px-5 py-3 text-start text-xs">
                      {r.target_type}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="border-border flex items-center justify-between border-t px-5 py-3 text-sm">
            <span className="text-fg-muted">
              صفحه {toPersianDigits(page)} از {toPersianDigits(pages)}
            </span>
            <div className="flex gap-2">
              <Button
                size="sm"
                variant="outline"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
              >
                قبلی
              </Button>
              <Button
                size="sm"
                variant="outline"
                disabled={page >= pages}
                onClick={() => setPage((p) => p + 1)}
              >
                بعدی
              </Button>
            </div>
          </div>
        </>
      )}
    </Card>
  );
}
