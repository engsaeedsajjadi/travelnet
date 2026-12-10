"use client";

import { formatJalaliDateTime, formatMoney } from "@travelnet/shared";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  DISPUTE_STATUS,
  EmptyState,
  ErrorState,
  Skeleton,
} from "@travelnet/ui";
import { api, downloadFile, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { fileInput, formData, textarea } from "@/components/tickets-view";
import { DISPUTE_REASONS } from "@/lib/phase7";
import type { Dispute, DisputeDetail, Page } from "@/lib/types";

type Tenant = "agency" | "supplier";
const OPEN = ["open", "under_review"];
const reasonLabel = (r: string) => DISPUTE_REASONS.find((x) => x.value === r)?.label ?? r;

function DisputeDetailCard({
  tenant,
  id,
  onBack,
}: {
  tenant: Tenant;
  id: string;
  onBack: () => void;
}) {
  const base = tenant === "agency" ? "/agencies/current" : "/suppliers/current";
  const opts = tenant === "agency" ? { agency: true } : { supplier: true };
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["disputes", tenant, id],
    queryFn: () => api<DisputeDetail>(`${base}/disputes/${id}`, opts),
  });
  const done = () => qc.invalidateQueries({ queryKey: ["disputes", tenant] });
  const evidence = useMutation({
    mutationFn: (fd: FormData) =>
      api(`${base}/disputes/${id}/evidence`, { method: "POST", body: fd, ...opts }),
    onSuccess: done,
  });
  const respond = useMutation({
    mutationFn: (response: string) =>
      api(`${base}/disputes/${id}/response`, { method: "POST", body: { response }, ...opts }),
    onSuccess: done,
  });
  const withdraw = useMutation({
    mutationFn: () => api(`${base}/disputes/${id}/withdraw`, { method: "POST", ...opts }),
    onSuccess: done,
  });
  if (q.isPending) return <Skeleton className="h-40" />;
  if (q.error) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />;
  const d = q.data;
  const st = DISPUTE_STATUS[d.status];
  const open = OPEN.includes(d.status);
  const err = evidence.error ?? respond.error ?? withdraw.error;
  const bookingHref =
    tenant === "agency" ? `/bookings/${d.booking_id}` : `/supplier/bookings/${d.booking_id}`;
  return (
    <Card>
      <CardHeader
        title={`اعتراض ${d.reference}`}
        description={`${reasonLabel(d.reason)} · ثبت ${formatJalaliDateTime(d.created_at)}`}
      />
      <CardBody>
        <div className="mb-4 flex flex-wrap items-center gap-2">
          {st ? <Badge tone={st.tone}>{st.label}</Badge> : null}
          <Link className="text-primary text-sm underline" href={bookingHref}>
            رزرو <span className="ltr inline-block">{d.booking_reference}</span>
          </Link>
          <Button size="sm" variant="ghost" onClick={onBack}>
            بازگشت به فهرست
          </Button>
        </div>
        <dl className="mb-4 grid gap-3 text-sm sm:grid-cols-3">
          <div>
            <dt className="text-fg-muted">مبلغ ادعا</dt>
            <dd>{formatMoney({ amount: d.claimed_amount, currency: d.currency })}</dd>
          </div>
          {d.decision_amount ? (
            <div>
              <dt className="text-fg-muted">مبلغ بازگشت داده‌شده</dt>
              <dd className="text-success font-medium">
                {formatMoney({ amount: d.decision_amount, currency: d.currency })}
              </dd>
            </div>
          ) : null}
        </dl>
        <p className="mb-3 text-sm whitespace-pre-wrap">{d.description}</p>
        {d.supplier_response ? (
          <div className="border-border mb-3 rounded-lg border p-3 text-sm">
            <div className="text-fg-muted mb-1 text-xs">پاسخ تأمین‌کننده</div>
            <p className="whitespace-pre-wrap">{d.supplier_response}</p>
          </div>
        ) : null}
        {d.decision_note ? (
          <div className="border-primary/30 bg-primary/5 mb-3 rounded-lg border p-3 text-sm">
            <div className="text-fg-muted mb-1 text-xs">رأی تراول‌نت</div>
            <p className="whitespace-pre-wrap">{d.decision_note}</p>
          </div>
        ) : null}

        <h3 className="mt-4 mb-2 text-sm font-bold">مدارک</h3>
        {d.evidence.length === 0 ? (
          <p className="text-fg-muted text-sm">مدرکی ثبت نشده است.</p>
        ) : (
          <ul className="flex flex-col gap-2 text-sm">
            {d.evidence.map((e) => (
              <li key={e.id} className="border-border rounded-md border p-2">
                <span className="text-fg-muted text-xs">
                  {e.side === "supplier"
                    ? "تأمین‌کننده"
                    : e.side === "platform"
                      ? "تراول‌نت"
                      : "خریدار"}{" "}
                  · {formatJalaliDateTime(e.created_at)}
                </span>
                {e.note ? <p>{e.note}</p> : null}
                {e.file_name ? (
                  <button
                    type="button"
                    className="text-primary text-xs underline"
                    onClick={() =>
                      downloadFile(
                        `${base}/disputes/${d.id}/evidence/${e.id}`,
                        e.file_name ?? "file",
                        opts,
                      )
                    }
                  >
                    دریافت فایل: {e.file_name}
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        )}

        {open ? (
          <div className="mt-4 flex flex-col gap-4">
            <form
              onSubmit={(e: FormEvent<HTMLFormElement>) => {
                e.preventDefault();
                const form = e.currentTarget;
                evidence.mutate(formData(form), { onSuccess: () => form.reset() });
              }}
              className="flex flex-col gap-3"
            >
              {textarea("note", "توضیح مدرک", false)}
              {fileInput("فایل مدرک (PDF، PNG یا JPEG)")}
              <div>
                <Button type="submit" variant="outline" loading={evidence.isPending}>
                  افزودن مدرک
                </Button>
              </div>
            </form>
            {tenant === "supplier" ? (
              <form
                onSubmit={(e: FormEvent<HTMLFormElement>) => {
                  e.preventDefault();
                  const v = new FormData(e.currentTarget).get("response");
                  respond.mutate(String(v ?? ""));
                }}
                className="flex flex-col gap-3"
              >
                {textarea("response", "پاسخ شما به اعتراض")}
                <div>
                  <Button type="submit" loading={respond.isPending}>
                    ثبت پاسخ
                  </Button>
                </div>
              </form>
            ) : (
              <div>
                <Button
                  variant="danger"
                  loading={withdraw.isPending}
                  onClick={() => withdraw.mutate()}
                >
                  پس گرفتن اعتراض
                </Button>
              </div>
            )}
          </div>
        ) : null}
        {err ? (
          <div className="mt-3">
            <ErrorState message={errorMessage(err)} />
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}

export function DisputesView({ tenant }: { tenant: Tenant }) {
  const base = tenant === "agency" ? "/agencies/current" : "/suppliers/current";
  const opts = tenant === "agency" ? { agency: true } : { supplier: true };
  const [selected, setSelected] = useState<string | null>(null);
  const list = useQuery({
    queryKey: ["disputes", tenant, "list"],
    queryFn: () => api<Page<Dispute>>(`${base}/disputes?page_size=50`, opts),
  });
  if (selected)
    return <DisputeDetailCard tenant={tenant} id={selected} onBack={() => setSelected(null)} />;
  return (
    <Card>
      <CardHeader
        title="اعتراض‌ها"
        description={
          tenant === "agency"
            ? "برای ثبت اعتراض، از صفحه جزئیات رزرو پرداخت‌شده اقدام کنید. رأی نهایی با تراول‌نت است."
            : "اعتراض آژانس‌ها و مسافران به رزروهای شما. مبلغی که بازگردانده شود از مانده حساب شما کسر می‌شود."
        }
      />
      {list.isPending ? (
        <Skeleton className="m-5 h-32" />
      ) : list.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />
        </div>
      ) : list.data.items.length === 0 ? (
        <EmptyState title="اعتراضی ثبت نشده است" />
      ) : (
        <ul className="divide-border divide-y text-sm">
          {list.data.items.map((d) => {
            const st = DISPUTE_STATUS[d.status];
            return (
              <li key={d.id}>
                <button
                  type="button"
                  onClick={() => setSelected(d.id)}
                  className="hover:bg-surface-muted flex w-full flex-wrap items-center justify-between gap-2 px-5 py-3 text-start"
                >
                  <span>
                    <span className="ltr inline-block font-medium">{d.reference}</span> ·{" "}
                    {reasonLabel(d.reason)}
                    <span className="text-fg-muted block text-xs">
                      {formatJalaliDateTime(d.created_at)} · ادعا{" "}
                      {formatMoney({ amount: d.claimed_amount, currency: d.currency })}
                    </span>
                  </span>
                  {st ? <Badge tone={st.tone}>{st.label}</Badge> : null}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
