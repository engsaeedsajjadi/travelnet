"use client";

import { formatJalaliDate, toPersianDigits } from "@travelnet/shared";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  Field,
  Skeleton,
  SUPPLIER_STATUS,
  cn,
} from "@travelnet/ui";
import { api, downloadFile, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import type { Contract, DocumentRow, Page, Supplier } from "@/lib/types";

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
const CONTRACT: Record<string, string> = {
  draft: "پیش‌نویس",
  active: "فعال",
  expired: "منقضی",
  terminated: "خاتمه‌یافته",
};

function askReason(label: string): string | null {
  const r = window.prompt(`دلیل «${label}» را بنویسید (در گزارش ممیزی ثبت می‌شود):`);
  return r && r.trim().length >= 3 ? r.trim() : null;
}

export default function SuppliersPage() {
  const qc = useQueryClient();
  const [status, setStatus] = useState<string>("pending_verification");
  const [selected, setSelected] = useState<Supplier | null>(null);
  const list = useQuery({
    queryKey: ["admin-suppliers", status],
    queryFn: () => api<Page<Supplier>>(`/admin/suppliers?status=${status}&page_size=50`),
  });
  const decide = useMutation({
    mutationFn: (v: { id: string; action: string; reason: string }) =>
      api<Supplier>(`/admin/suppliers/${v.id}/${v.action}`, {
        method: "POST",
        body: { reason: v.reason },
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-suppliers"] }),
  });
  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader
          title="تأمین‌کنندگان"
          description="احراز، تعلیق، قراردادها و بررسی مدارک. هر تصمیم در گزارش ممیزی ثبت می‌شود."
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
                status === f
                  ? "bg-primary text-primary-fg"
                  : "text-fg-muted hover:bg-surface-muted",
              )}
            >
              {SUPPLIER_STATUS[f]?.label}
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
                  <th className="px-5 py-3 text-start font-medium">تأمین‌کننده</th>
                  <th className="px-5 py-3 text-start font-medium">شناسه ملی</th>
                  <th className="px-5 py-3 text-start font-medium">ثبت</th>
                  <th className="px-5 py-3 text-start font-medium">وضعیت</th>
                  <th className="px-5 py-3" />
                </tr>
              </thead>
              <tbody className="divide-border divide-y">
                {list.data.items.map((s) => (
                  <tr key={s.id} className={selected?.id === s.id ? "bg-surface-muted" : undefined}>
                    <td className="px-5 py-3">
                      <button className="text-start" onClick={() => setSelected(s)}>
                        <p className="text-accent font-medium underline">{s.name_fa}</p>
                        <p className="text-fg-muted text-xs">
                          {s.legal_name} · {s.kind}
                        </p>
                      </button>
                    </td>
                    <td className="px-5 py-3">
                      {s.national_id ? toPersianDigits(s.national_id) : "—"}
                    </td>
                    <td className="px-5 py-3 whitespace-nowrap">
                      {formatJalaliDate(s.created_at)}
                    </td>
                    <td className="px-5 py-3">
                      <Badge tone={SUPPLIER_STATUS[s.status]?.tone}>
                        {SUPPLIER_STATUS[s.status]?.label}
                      </Badge>
                    </td>
                    <td className="px-5 py-3">
                      <div className="flex justify-end gap-2">
                        {(ACTIONS[s.status] ?? []).map((x) => (
                          <Button
                            key={x.action}
                            size="sm"
                            variant={x.variant}
                            onClick={() => {
                              const reason = askReason(x.label);
                              if (reason) decide.mutate({ id: s.id, action: x.action, reason });
                            }}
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
      {selected ? <SupplierDetail supplier={selected} /> : null}
    </div>
  );
}

function SupplierDetail({ supplier }: { supplier: Supplier }) {
  const qc = useQueryClient();
  const cKey = ["admin-contracts", supplier.id];
  const dKey = ["admin-supplier-docs", supplier.id];
  const contracts = useQuery({
    queryKey: cKey,
    queryFn: () => api<Contract[]>(`/admin/suppliers/${supplier.id}/contracts`),
  });
  const docs = useQuery({
    queryKey: dKey,
    queryFn: () => api<DocumentRow[]>(`/admin/suppliers/${supplier.id}/documents`),
  });
  const [form, setForm] = useState({ reference: "", percent: "", from: "", days: "7" });
  const create = useMutation({
    mutationFn: () =>
      api<Contract>(`/admin/suppliers/${supplier.id}/contracts`, {
        method: "POST",
        body: {
          reference: form.reference,
          // percent with up to two decimals -> basis points, integer only
          commission_bps: Math.round(Number(form.percent) * 100),
          settlement_days: Number(form.days),
          valid_from: form.from,
        },
      }),
    onSuccess: () => {
      setForm({ reference: "", percent: "", from: "", days: "7" });
      void qc.invalidateQueries({ queryKey: cKey });
    },
  });
  const setStatus = useMutation({
    mutationFn: (v: { id: string; status: string; reason: string }) =>
      api<Contract>(`/admin/supplier-contracts/${v.id}/status`, {
        method: "POST",
        body: { status: v.status, reason: v.reason },
      }),
    onSettled: () => qc.invalidateQueries({ queryKey: cKey }),
  });
  const review = useMutation({
    mutationFn: (v: { id: string; decision: string; reason?: string }) =>
      api<DocumentRow>(`/admin/supplier-documents/${v.id}/review`, {
        method: "POST",
        body: { decision: v.decision, reason: v.reason },
      }),
    onSettled: () => qc.invalidateQueries({ queryKey: dKey }),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };
  const err = create.error ?? setStatus.error ?? review.error;
  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <Card>
        <CardHeader title={`قراردادهای ${supplier.name_fa}`} />
        <CardBody className="flex flex-col gap-4">
          {err ? <ErrorState message={errorMessage(err)} /> : null}
          {contracts.data?.length ? (
            <ul className="divide-border divide-y text-sm">
              {contracts.data.map((c) => (
                <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <span className="ltr">{c.reference}</span>
                  <span>{(c.commission_bps / 100).toLocaleString("fa-IR")}٪</span>
                  <span>{formatJalaliDate(c.valid_from)}</span>
                  <Badge tone={c.status === "active" ? "success" : "neutral"}>
                    {CONTRACT[c.status]}
                  </Badge>
                  {c.status === "draft" ? (
                    <Button
                      size="sm"
                      onClick={() => {
                        const reason = askReason("فعال‌سازی قرارداد");
                        if (reason) setStatus.mutate({ id: c.id, status: "active", reason });
                      }}
                    >
                      فعال‌سازی
                    </Button>
                  ) : null}
                  {c.status === "active" ? (
                    <Button
                      size="sm"
                      variant="danger"
                      onClick={() => {
                        const reason = askReason("خاتمه قرارداد");
                        if (reason) setStatus.mutate({ id: c.id, status: "terminated", reason });
                      }}
                    >
                      خاتمه
                    </Button>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-fg-muted text-sm">قراردادی ثبت نشده است.</p>
          )}
          <form onSubmit={submit} className="grid gap-3 md:grid-cols-2">
            <Field
              label="شماره قرارداد"
              ltr
              required
              pattern="[A-Za-z0-9/_-]{2,64}"
              value={form.reference}
              onChange={(e) => setForm({ ...form, reference: e.target.value })}
            />
            <Field
              label="کمیسیون (درصد)"
              ltr
              required
              inputMode="decimal"
              pattern="\d{1,3}(\.\d{1,2})?"
              value={form.percent}
              onChange={(e) => setForm({ ...form, percent: e.target.value })}
            />
            <Field
              label="شروع اعتبار"
              type="date"
              ltr
              required
              value={form.from}
              onChange={(e) => setForm({ ...form, from: e.target.value })}
            />
            <Field
              label="روزهای تسویه"
              type="number"
              min={0}
              max={365}
              value={form.days}
              onChange={(e) => setForm({ ...form, days: e.target.value })}
            />
            <Button type="submit" loading={create.isPending} className="md:col-span-2">
              ثبت قرارداد (پیش‌نویس)
            </Button>
          </form>
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="مدارک" />
        {docs.isPending ? (
          <CardBody>
            <Skeleton className="h-20" />
          </CardBody>
        ) : !docs.data?.length ? (
          <EmptyState title="مدرکی بارگذاری نشده است" />
        ) : (
          <ul className="divide-border divide-y text-sm">
            {docs.data.map((d) => (
              <li
                key={d.id}
                className="flex flex-wrap items-center justify-between gap-2 px-5 py-2"
              >
                <button
                  className="text-accent underline"
                  onClick={() =>
                    void downloadFile(`/admin/supplier-documents/${d.id}/download`, d.file_name)
                  }
                >
                  {d.file_name}
                </button>
                <span className="text-fg-muted">{d.kind}</span>
                <Badge
                  tone={
                    d.review_status === "approved"
                      ? "success"
                      : d.review_status === "rejected"
                        ? "danger"
                        : "warning"
                  }
                >
                  {d.review_status === "approved"
                    ? "تأیید شده"
                    : d.review_status === "rejected"
                      ? "رد شده"
                      : "در انتظار"}
                </Badge>
                <div className="flex gap-1">
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => review.mutate({ id: d.id, decision: "approved" })}
                  >
                    تأیید
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => {
                      const reason = askReason("رد مدرک");
                      if (reason) review.mutate({ id: d.id, decision: "rejected", reason });
                    }}
                  >
                    رد
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
