"use client";

import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  Field,
  PARTNERSHIP_STATUS,
  SERVICE_LABELS,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { Page, Partnership, SupplierDirectoryEntry } from "@/lib/types";
import { SUPPLIER_KINDS } from "@/lib/types";

export default function SupplierDirectoryPage() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const list = useQuery({
    queryKey: ["marketplace", "suppliers", q],
    queryFn: () =>
      api<Page<SupplierDirectoryEntry>>(
        `/marketplace/suppliers?page_size=50${q.trim() ? `&q=${encodeURIComponent(q.trim())}` : ""}`,
        { agency: true },
      ),
  });
  const request = useMutation({
    mutationFn: (supplier_id: string) =>
      api<Partnership>("/marketplace/partnerships", {
        method: "POST",
        body: { supplier_id },
        agency: true,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["marketplace"] }),
  });

  return (
    <Card>
      <CardHeader
        title="تأمین‌کنندگان"
        description="تأمین‌کنندگان احرازشده تراول‌نت. با درخواست همکاری، به محصولات ویژه همکاران و کمیسیون توافقی دسترسی پیدا می‌کنید."
      />
      <div className="border-border border-b p-5">
        <Field label="جستجوی نام" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {request.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(request.error)} />
        </div>
      ) : null}
      {list.isPending ? (
        <Skeleton className="m-5 h-32" />
      ) : list.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />
        </div>
      ) : list.data.items.length === 0 ? (
        <EmptyState title="تأمین‌کننده‌ای پیدا نشد" />
      ) : (
        <ul className="divide-border divide-y">
          {list.data.items.map((s) => {
            const st = s.partnership_status ? PARTNERSHIP_STATUS[s.partnership_status] : null;
            const canRequest =
              !s.partnership_status || !["pending", "active"].includes(s.partnership_status);
            return (
              <li
                key={s.id}
                className="flex flex-wrap items-center justify-between gap-3 px-5 py-4"
              >
                <div>
                  <p className="font-medium">{s.name_fa}</p>
                  <p className="text-fg-muted text-sm">
                    {SUPPLIER_KINDS[s.kind] ?? s.kind} ·{" "}
                    {s.service_types.map((t) => SERVICE_LABELS[t] ?? t).join("، ")}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  {st ? <Badge tone={st.tone}>{st.label}</Badge> : null}
                  {canRequest ? (
                    <Button
                      size="sm"
                      variant="secondary"
                      disabled={request.isPending}
                      onClick={() => request.mutate(s.id)}
                    >
                      درخواست همکاری
                    </Button>
                  ) : null}
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
