"use client";

import { formatJalaliDate } from "@travelnet/shared";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  SERVICE_LABELS,
  Select,
  Skeleton,
} from "@travelnet/ui";
import { api, downloadFile, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type FormEvent } from "react";
import type { Capability, Contract, DocumentRow } from "@/lib/types";
import { SUPPLIER_KINDS } from "@/lib/types";
import { useCurrentSupplier } from "@/lib/use-supplier";

const DOC_KINDS: Record<string, string> = {
  license: "مجوز فعالیت",
  registration: "آگهی تأسیس / ثبت",
  contract: "قرارداد",
  national_card: "کارت ملی مدیرعامل",
  other: "سایر",
};
const REVIEW: Record<string, { label: string; tone: "warning" | "success" | "danger" }> = {
  pending: { label: "در انتظار بررسی", tone: "warning" },
  approved: { label: "تأیید شده", tone: "success" },
  rejected: { label: "رد شده", tone: "danger" },
};
const CONTRACT: Record<string, string> = {
  draft: "پیش‌نویس",
  active: "فعال",
  expired: "منقضی",
  terminated: "خاتمه‌یافته",
};

export default function SupplierOverviewPage() {
  const supplier = useCurrentSupplier();
  const qc = useQueryClient();
  const s = supplier.data!;
  const caps = useQuery({
    queryKey: ["supplier", "caps"],
    queryFn: () => api<Capability[]>("/suppliers/current/capabilities", { supplier: true }),
  });
  const contracts = useQuery({
    queryKey: ["supplier", "contracts"],
    queryFn: () => api<Contract[]>("/suppliers/current/contracts", { supplier: true }),
  });
  const docs = useQuery({
    queryKey: ["supplier", "docs"],
    queryFn: () => api<DocumentRow[]>("/suppliers/current/documents", { supplier: true }),
  });
  const resubmit = useMutation({
    mutationFn: () => api("/suppliers/current/resubmit", { method: "POST", supplier: true }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["supplier", "current"] }),
  });
  const [kind, setKind] = useState("license");
  const fileRef = useRef<HTMLInputElement>(null);
  const upload = useMutation({
    mutationFn: (file: File) => {
      const fd = new FormData();
      fd.set("kind", kind);
      fd.set("file", file);
      return api<DocumentRow>("/suppliers/current/documents", {
        method: "POST",
        body: fd,
        supplier: true,
      });
    },
    onSuccess: () => {
      if (fileRef.current) fileRef.current.value = "";
      void qc.invalidateQueries({ queryKey: ["supplier", "docs"] });
    },
  });
  const onUpload = (e: FormEvent) => {
    e.preventDefault();
    const f = fileRef.current?.files?.[0];
    if (f) upload.mutate(f);
  };

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <CardHeader title="وضعیت حساب" />
        <CardBody className="flex flex-col gap-3 text-sm">
          <p>
            نوع: <strong>{SUPPLIER_KINDS[s.kind] ?? s.kind}</strong>
          </p>
          {s.status === "pending_verification" ? (
            <p className="text-fg-muted">
              حساب شما در انتظار احراز است. مدارک را بارگذاری کنید؛ پس از احراز و فعال شدن قرارداد،
              می‌توانید محصولات را برای انتشار ارسال کنید.
            </p>
          ) : null}
          {s.status === "rejected" ? (
            <div className="flex flex-col gap-2">
              <ErrorState message={`دلیل رد: ${s.status_reason ?? "—"}`} />
              <Button size="sm" onClick={() => resubmit.mutate()} loading={resubmit.isPending}>
                ارسال مجدد برای بررسی
              </Button>
            </div>
          ) : null}
          <div>
            <p className="mb-2 font-medium">خدمات مجاز</p>
            {caps.isPending ? (
              <Skeleton className="h-8" />
            ) : (
              <div className="flex flex-wrap gap-2">
                {(caps.data ?? []).map((c) => (
                  <Badge key={c.service_type} tone="info">
                    {SERVICE_LABELS[c.service_type]} ·{" "}
                    {c.booking_mode === "instant" ? "آنی" : "درخواستی"}
                  </Badge>
                ))}
              </div>
            )}
          </div>
        </CardBody>
      </Card>

      <Card>
        <CardHeader title="قراردادها" description="قراردادها توسط تراول‌نت ثبت و فعال می‌شوند." />
        {contracts.isPending ? (
          <CardBody>
            <Skeleton className="h-20" />
          </CardBody>
        ) : !contracts.data?.length ? (
          <EmptyState title="هنوز قراردادی ثبت نشده است" />
        ) : (
          <ul className="divide-border divide-y text-sm">
            {contracts.data.map((c) => (
              <li key={c.id} className="flex items-center justify-between px-5 py-3">
                <span className="ltr">{c.reference}</span>
                <span>کمیسیون {(c.commission_bps / 100).toLocaleString("fa-IR")}٪</span>
                <span>از {formatJalaliDate(c.valid_from)}</span>
                <Badge tone={c.status === "active" ? "success" : "neutral"}>
                  {CONTRACT[c.status] ?? c.status}
                </Badge>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card className="lg:col-span-2">
        <CardHeader
          title="مدارک"
          description="PDF، PNG یا JPEG تا ۱۰ مگابایت. فایل‌ها خصوصی نگهداری می‌شوند."
        />
        <CardBody className="flex flex-col gap-4">
          <form onSubmit={onUpload} className="grid items-end gap-3 md:grid-cols-[12rem_1fr_auto]">
            <Select
              label="نوع مدرک"
              value={kind}
              onChange={(e) => setKind(e.target.value)}
              options={Object.entries(DOC_KINDS).map(([value, label]) => ({ value, label }))}
            />
            <label className="flex flex-col gap-1.5 text-sm font-medium">
              فایل
              <input
                ref={fileRef}
                type="file"
                required
                accept="application/pdf,image/png,image/jpeg"
                className="border-border bg-surface h-11 rounded-md border px-3 py-2 text-sm font-normal"
              />
            </label>
            <Button type="submit" loading={upload.isPending}>
              بارگذاری
            </Button>
          </form>
          {upload.error ? <ErrorState message={errorMessage(upload.error)} /> : null}
          {docs.data?.length ? (
            <ul className="divide-border divide-y text-sm">
              {docs.data.map((d) => (
                <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                  <span>{DOC_KINDS[d.kind] ?? d.kind}</span>
                  <button
                    type="button"
                    className="text-accent underline"
                    onClick={() =>
                      void downloadFile(
                        `/suppliers/current/documents/${d.id}/download`,
                        d.file_name,
                        { supplier: true },
                      )
                    }
                  >
                    {d.file_name}
                  </button>
                  <span className="text-fg-muted">{formatJalaliDate(d.created_at)}</span>
                  <Badge tone={REVIEW[d.review_status]?.tone ?? "neutral"}>
                    {REVIEW[d.review_status]?.label ?? d.review_status}
                  </Badge>
                </li>
              ))}
            </ul>
          ) : null}
        </CardBody>
      </Card>
    </div>
  );
}
