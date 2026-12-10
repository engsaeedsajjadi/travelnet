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
  Field,
  Select,
  Skeleton,
} from "@travelnet/ui";
import { api, downloadFile, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { tomanToRial } from "@/lib/money";
import type { Dispute, DisputeDetail, Page } from "@/lib/types";

const REASONS: Record<string, string> = {
  service_not_provided: "خدمت ارائه نشد",
  quality: "کیفیت",
  overcharge: "دریافت مبلغ اضافه",
  cancellation: "اختلاف در لغو",
  other: "سایر",
};
const SIDE: Record<string, string> = {
  agency: "آژانس",
  customer: "مسافر",
  supplier: "تأمین‌کننده",
  platform: "تراول‌نت",
};

function DisputePanel({ id, onBack }: { id: string; onBack: () => void }) {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["admin", "disputes", id],
    queryFn: () => api<DisputeDetail>(`/admin/disputes/${id}`),
  });
  const done = () => qc.invalidateQueries({ queryKey: ["admin", "disputes"] });
  const review = useMutation({
    mutationFn: () => api(`/admin/disputes/${id}/review`, { method: "POST" }),
    onSuccess: done,
  });
  const decide = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api(`/admin/disputes/${id}/decision`, { method: "POST", body }),
    onSuccess: done,
  });
  const [outcome, setOutcome] = useState("refund");
  const [formError, setFormError] = useState<string | null>(null);
  if (q.isPending) return <Skeleton className="h-40" />;
  if (q.error) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />;
  const d = q.data;
  const st = DISPUTE_STATUS[d.status];
  const open = d.status === "open" || d.status === "under_review";
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    let amount: number | null = null;
    if (outcome === "refund") {
      amount = tomanToRial(String(f.get("amount") ?? ""));
      if (amount === null || amount > (d.refundable ?? 0)) {
        setFormError("مبلغ باید بیشتر از صفر و حداکثر برابر مانده قابل بازپرداخت باشد.");
        return;
      }
    }
    setFormError(null);
    decide.mutate({ version: d.version, outcome, amount, note: f.get("note") });
  };
  return (
    <Card>
      <CardHeader
        title={`اعتراض ${d.reference}`}
        description={`رزرو ${d.booking_reference ?? ""} · ${SIDE[d.opened_by_side] ?? ""} · ${
          REASONS[d.reason] ?? d.reason
        } · ${formatJalaliDateTime(d.created_at)}`}
      />
      <CardBody>
        <div className="mb-4 flex flex-wrap items-center gap-2">
          {st ? <Badge tone={st.tone}>{st.label}</Badge> : null}
          <span className="text-sm">
            ادعا: {formatMoney({ amount: d.claimed_amount, currency: d.currency })} · مانده قابل
            بازپرداخت: {formatMoney({ amount: d.refundable ?? 0, currency: d.currency })}
          </span>
          <Button size="sm" variant="ghost" onClick={onBack}>
            بازگشت
          </Button>
        </div>
        <p className="mb-3 text-sm whitespace-pre-wrap">{d.description}</p>
        {d.supplier_response ? (
          <div className="border-border mb-3 rounded-lg border p-3 text-sm">
            <div className="text-fg-muted mb-1 text-xs">پاسخ تأمین‌کننده</div>
            <p className="whitespace-pre-wrap">{d.supplier_response}</p>
          </div>
        ) : (
          <p className="text-fg-muted mb-3 text-sm">تأمین‌کننده هنوز پاسخی نداده است.</p>
        )}
        <h3 className="mb-2 text-sm font-bold">مدارک</h3>
        {d.evidence.length === 0 ? (
          <p className="text-fg-muted text-sm">مدرکی ثبت نشده است.</p>
        ) : (
          <ul className="mb-4 flex flex-col gap-2 text-sm">
            {d.evidence.map((e) => (
              <li key={e.id} className="border-border rounded-md border p-2">
                <span className="text-fg-muted text-xs">
                  {SIDE[e.side] ?? e.side} · {formatJalaliDateTime(e.created_at)}
                </span>
                {e.note ? <p>{e.note}</p> : null}
                {e.file_name ? (
                  <button
                    type="button"
                    className="text-primary text-xs underline"
                    onClick={() =>
                      downloadFile(
                        `/admin/disputes/${d.id}/evidence/${e.id}`,
                        e.file_name ?? "file",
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
        {d.decision_note ? (
          <div className="border-primary/30 bg-primary/5 rounded-lg border p-3 text-sm">
            <div className="text-fg-muted mb-1 text-xs">
              رأی · {d.decided_at ? formatJalaliDateTime(d.decided_at) : ""}
            </div>
            {d.decision_amount ? (
              <p className="font-medium">
                مبلغ بازپرداخت: {formatMoney({ amount: d.decision_amount, currency: d.currency })}
              </p>
            ) : null}
            <p>{d.decision_note}</p>
          </div>
        ) : null}
        {open ? (
          <div className="mt-4 flex flex-col gap-4">
            {d.status === "open" ? (
              <div>
                <Button
                  variant="outline"
                  loading={review.isPending}
                  onClick={() => review.mutate()}
                >
                  شروع بررسی
                </Button>
              </div>
            ) : null}
            <form
              onSubmit={submit}
              className="border-border flex flex-col gap-3 rounded-md border p-4"
            >
              <p className="text-fg-muted text-xs">
                بازپرداخت از حساب تأمین‌کننده کسر می‌شود و به کیف پول آژانس (B2B) یا صف بازپرداخت
                درگاه (مسافر) می‌رود. این ثبت قابل بازگشت نیست.
              </p>
              <Select
                label="رأی"
                value={outcome}
                onChange={(e) => setOutcome(e.target.value)}
                options={[
                  { value: "refund", label: "بازپرداخت" },
                  { value: "rejected", label: "رد اعتراض" },
                ]}
              />
              {outcome === "refund" ? (
                <Field
                  label="مبلغ بازپرداخت (تومان)"
                  name="amount"
                  inputMode="numeric"
                  ltr
                  error={formError ?? undefined}
                />
              ) : null}
              <Field label="شرح رأی" name="note" required minLength={5} />
              <div>
                <Button
                  type="submit"
                  variant={outcome === "refund" ? "primary" : "danger"}
                  loading={decide.isPending}
                >
                  ثبت رأی نهایی
                </Button>
              </div>
            </form>
          </div>
        ) : null}
        {review.error || decide.error ? (
          <div className="mt-3">
            <ErrorState message={errorMessage(review.error ?? decide.error)} />
          </div>
        ) : null}
      </CardBody>
    </Card>
  );
}

export default function DisputesPage() {
  const [selected, setSelected] = useState<string | null>(null);
  const [status, setStatus] = useState("active");
  const list = useQuery({
    queryKey: ["admin", "disputes", "list", status],
    queryFn: () =>
      api<Page<Dispute>>(`/admin/disputes?page_size=50${status ? `&status=${status}` : ""}`),
  });
  if (selected) return <DisputePanel id={selected} onBack={() => setSelected(null)} />;
  return (
    <Card>
      <CardHeader title="اعتراض‌ها" />
      <div className="px-5 pb-3">
        <Select
          label="وضعیت"
          value={status}
          placeholder="همه"
          onChange={(e) => setStatus(e.target.value)}
          options={[
            { value: "active", label: "باز و در حال بررسی" },
            ...Object.entries(DISPUTE_STATUS).map(([value, v]) => ({ value, label: v.label })),
          ]}
        />
      </div>
      {list.isPending ? (
        <Skeleton className="m-5 h-32" />
      ) : list.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />
        </div>
      ) : list.data.items.length === 0 ? (
        <EmptyState title="اعتراضی نیست" />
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
                    {REASONS[d.reason] ?? d.reason}
                    <span className="text-fg-muted block text-xs">
                      {SIDE[d.opened_by_side]} · {formatJalaliDateTime(d.created_at)} · ادعا{" "}
                      {formatMoney({ amount: d.claimed_amount, currency: d.currency })}
                      {d.supplier_response ? " · تأمین‌کننده پاسخ داده" : ""}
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
