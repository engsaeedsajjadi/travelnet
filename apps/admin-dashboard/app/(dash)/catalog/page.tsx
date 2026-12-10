"use client";

import { formatJalaliDate } from "@travelnet/shared";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  PRODUCT_STATUS,
  SERVICE_LABELS,
  Skeleton,
  cn,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { Page, Product } from "@/lib/types";

const FILTERS = ["pending_review", "published", "suspended", "rejected"] as const;
const ACTIONS: Record<
  string,
  { action: string; label: string; variant: "primary" | "danger" | "outline"; note: boolean }[]
> = {
  pending_review: [
    { action: "publish", label: "انتشار", variant: "primary", note: false },
    { action: "reject", label: "رد", variant: "danger", note: true },
  ],
  published: [{ action: "suspend", label: "تعلیق", variant: "danger", note: true }],
  suspended: [{ action: "reinstate", label: "انتشار مجدد", variant: "outline", note: false }],
  rejected: [],
};

export default function CatalogModerationPage() {
  const qc = useQueryClient();
  const [status, setStatus] = useState<string>("pending_review");
  const list = useQuery({
    queryKey: ["admin-products", status],
    queryFn: () => api<Page<Product>>(`/admin/catalog/products?status=${status}&page_size=50`),
  });
  const act = useMutation({
    mutationFn: (v: { id: string; action: string; note?: string }) =>
      api<Product>(`/admin/catalog/products/${v.id}/${v.action}`, {
        method: "POST",
        body: { note: v.note },
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-products"] }),
  });
  const run = (id: string, a: (typeof ACTIONS)[string][number]) => {
    let note: string | undefined;
    if (a.note) {
      const n = window.prompt(`توضیح «${a.label}» (به تأمین‌کننده نمایش داده می‌شود):`);
      if (!n || n.trim().length < 3) return;
      note = n.trim();
    }
    act.mutate({ id, action: a.action, note });
  };
  return (
    <Card>
      <CardHeader
        title="بررسی و انتشار محصولات"
        description="انتشار فقط برای تأمین‌کننده احرازشده با قرارداد فعال ممکن است."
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
            {PRODUCT_STATUS[f]?.label}
          </button>
        ))}
      </div>
      {act.error ? (
        <div className="px-5 pt-4">
          <ErrorState message={errorMessage(act.error)} />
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
                <th className="px-5 py-3 text-start font-medium">محصول</th>
                <th className="px-5 py-3 text-start font-medium">تأمین‌کننده</th>
                <th className="px-5 py-3 text-start font-medium">نوع</th>
                <th className="px-5 py-3 text-start font-medium">اعتبار</th>
                <th className="px-5 py-3 text-start font-medium">وضعیت</th>
                <th className="px-5 py-3" />
              </tr>
            </thead>
            <tbody className="divide-border divide-y">
              {list.data.items.map((p) => (
                <tr key={p.id}>
                  <td className="px-5 py-3">
                    <p className="font-medium">{p.title_fa}</p>
                    <p className="text-fg-muted text-xs">
                      {p.visibility === "public"
                        ? "عمومی"
                        : p.visibility === "b2b"
                          ? "B2B"
                          : "خصوصی"}{" "}
                      · {p.booking_mode === "instant" ? "رزرو آنی" : "درخواستی"}
                    </p>
                  </td>
                  <td className="px-5 py-3">{p.supplier.name_fa}</td>
                  <td className="px-5 py-3">{SERVICE_LABELS[p.service_type]}</td>
                  <td className="px-5 py-3 whitespace-nowrap">
                    {formatJalaliDate(p.valid_from)}
                    {p.valid_to ? ` تا ${formatJalaliDate(p.valid_to)}` : ""}
                  </td>
                  <td className="px-5 py-3">
                    <Badge tone={PRODUCT_STATUS[p.status]?.tone}>
                      {PRODUCT_STATUS[p.status]?.label}
                    </Badge>
                  </td>
                  <td className="px-5 py-3">
                    <div className="flex justify-end gap-2">
                      {(ACTIONS[p.status] ?? []).map((a) => (
                        <Button
                          key={a.action}
                          size="sm"
                          variant={a.variant}
                          loading={act.isPending && act.variables?.id === p.id}
                          onClick={() => run(p.id, a)}
                        >
                          {a.label}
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
