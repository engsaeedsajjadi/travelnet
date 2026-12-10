"use client";

import { formatJalaliDate, toPersianDigits } from "@travelnet/shared";
import {
  AGENCY_STATUS,
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  Skeleton,
  cn,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { Agency, Page } from "@/lib/types";

const FILTERS = ["pending_verification", "verified", "rejected", "suspended"] as const;
const ACTIONS: Record<
  string,
  { action: string; label: string; variant: "primary" | "danger" | "outline" }[]
> = {
  pending_verification: [
    { action: "verify", label: "تایید", variant: "primary" },
    { action: "reject", label: "رد", variant: "danger" },
  ],
  verified: [{ action: "suspend", label: "تعلیق", variant: "danger" }],
  suspended: [{ action: "reactivate", label: "رفع تعلیق", variant: "outline" }],
  rejected: [],
};

export default function AgenciesPage() {
  const qc = useQueryClient();
  const [status, setStatus] = useState<string>(() =>
    typeof window !== "undefined"
      ? (new URLSearchParams(window.location.search).get("status") ?? "pending_verification")
      : "pending_verification",
  );
  const list = useQuery({
    queryKey: ["admin-agencies", status],
    queryFn: () => api<Page<Agency>>(`/admin/agencies?status=${status}&page_size=50`),
  });
  const decide = useMutation({
    mutationFn: (v: { id: string; action: string; reason: string }) =>
      api<Agency>(`/admin/agencies/${v.id}/${v.action}`, {
        method: "POST",
        body: { reason: v.reason },
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-agencies"] }),
  });
  const act = (id: string, action: string, label: string) => {
    const reason = window.prompt(`دلیل «${label}» را بنویسید (در گزارش ممیزی ثبت می‌شود):`);
    if (reason && reason.trim().length >= 3) decide.mutate({ id, action, reason: reason.trim() });
  };
  return (
    <Card>
      <CardHeader
        title="احراز آژانس‌ها"
        description="هر تصمیم با دلیل و شناسه مدیر در گزارش ممیزی ثبت می‌شود."
      />
      <div role="tablist" className="border-border flex gap-1 overflow-x-auto border-b px-5 py-3">
        {FILTERS.map((f) => (
          <button
            key={f}
            role="tab"
            aria-selected={status === f}
            onClick={() => setStatus(f)}
            className={cn(
              "rounded-md px-3 py-1.5 text-sm",
              status === f ? "bg-primary text-primary-fg" : "text-fg-muted hover:bg-surface-muted",
            )}
          >
            {AGENCY_STATUS[f]?.label}
          </button>
        ))}
      </div>
      {decide.error ? (
        <div className="px-5 pt-4">
          <ErrorState message={errorMessage(decide.error)} />
        </div>
      ) : null}
      {list.isPending ? (
        <div className="p-5">
          <Skeleton className="h-40" />
        </div>
      ) : list.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(list.error)} />
        </div>
      ) : list.data.items.length === 0 ? (
        <EmptyState title="موردی وجود ندارد" />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-surface-muted text-fg-muted">
              <tr>
                <th className="px-5 py-3 text-start font-medium">آژانس</th>
                <th className="px-5 py-3 text-start font-medium">شناسه ملی</th>
                <th className="px-5 py-3 text-start font-medium">مجوز</th>
                <th className="px-5 py-3 text-start font-medium">ثبت</th>
                <th className="px-5 py-3 text-start font-medium">وضعیت</th>
                <th className="px-5 py-3" />
              </tr>
            </thead>
            <tbody className="divide-border divide-y">
              {list.data.items.map((a) => (
                <tr key={a.id}>
                  <td className="px-5 py-3">
                    <p className="font-medium">{a.name_fa}</p>
                    <p className="text-fg-muted text-xs">
                      {a.legal_name} · {a.city ?? ""}
                    </p>
                  </td>
                  <td className="px-5 py-3">
                    {a.national_id ? toPersianDigits(a.national_id) : "—"}
                  </td>
                  <td className="ltr px-5 py-3 text-start">{a.license_number ?? "—"}</td>
                  <td className="px-5 py-3 whitespace-nowrap">{formatJalaliDate(a.created_at)}</td>
                  <td className="px-5 py-3">
                    <Badge tone={AGENCY_STATUS[a.status]?.tone}>
                      {AGENCY_STATUS[a.status]?.label}
                    </Badge>
                  </td>
                  <td className="px-5 py-3">
                    <div className="flex justify-end gap-2">
                      {(ACTIONS[a.status] ?? []).map((x) => (
                        <Button
                          key={x.action}
                          size="sm"
                          variant={x.variant}
                          onClick={() => act(a.id, x.action, x.label)}
                        >
                          {x.label}
                        </Button>
                      ))}
                    </div>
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
