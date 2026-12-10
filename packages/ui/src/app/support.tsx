"use client";

import type { Schemas } from "@travelnet/contracts";
import { formatJalaliDateTime, formatMoney, parseIrrInput } from "@travelnet/shared";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { Badge, DISPUTE_STATUS, TICKET_PRIORITY, TICKET_STATUS } from "../components/badge";
import { Button } from "../components/button";
import { Card, CardBody, CardHeader } from "../components/card";
import { Field } from "../components/field";
import { Select } from "../components/select";
import { EmptyState, ErrorState, Skeleton } from "../components/states";
import { api, downloadFile, errorMessage } from "./api";

/** Who is acting: an agency, a supplier, or a signed-in customer (B2C). */
export type SupportScope = "agency" | "supplier" | "customer";

type Ticket = Schemas["TicketOut"];
type TicketDetail = Schemas["TicketDetailOut"];
type Dispute = Schemas["DisputeOut"];
type DisputeDetail = Schemas["DisputeDetailOut"];
interface Page<T> {
  items: T[];
  total: number;
}

const BASE: Record<SupportScope, string> = {
  agency: "/agencies/current",
  supplier: "/suppliers/current",
  customer: "/me",
};
const OPTS: Record<SupportScope, { agency?: boolean; supplier?: boolean }> = {
  agency: { agency: true },
  supplier: { supplier: true },
  customer: {},
};
const BOOKING_HREF: Record<SupportScope, (id: string) => string> = {
  agency: (id) => `/bookings/${id}`,
  supplier: (id) => `/supplier/bookings/${id}`,
  customer: (id) => `/account/bookings/${id}`,
};

export const TICKET_CATEGORIES: Array<{ value: string; label: string }> = [
  { value: "booking", label: "رزرو" },
  { value: "payment", label: "پرداخت و مالی" },
  { value: "account", label: "حساب کاربری" },
  { value: "technical", label: "مشکل فنی" },
  { value: "other", label: "سایر" },
];

export const PRIORITIES: Array<{ value: string; label: string }> = [
  { value: "low", label: "کم" },
  { value: "normal", label: "عادی" },
  { value: "high", label: "زیاد" },
  { value: "urgent", label: "فوری" },
];

export const DISPUTE_REASONS: Array<{ value: string; label: string }> = [
  { value: "service_not_provided", label: "خدمت ارائه نشد" },
  { value: "quality", label: "کیفیت با توضیحات تطابق نداشت" },
  { value: "overcharge", label: "مبلغ اضافه دریافت شد" },
  { value: "cancellation", label: "اختلاف در لغو" },
  { value: "other", label: "سایر" },
];

/** Form data without an empty file input (no file chosen). */
export function formData(form: HTMLFormElement): FormData {
  const fd = new FormData(form);
  const f = fd.get("file");
  if (f instanceof File && !f.name) fd.delete("file");
  return fd;
}

export function textarea(name: string, label: string, required = true) {
  return (
    <label className="flex flex-col gap-1.5 text-sm font-medium">
      {label}
      <textarea
        name={name}
        required={required}
        rows={4}
        maxLength={8000}
        className="border-border bg-surface focus:border-ring rounded-md border px-3 py-2 text-sm font-normal focus:outline-none"
      />
    </label>
  );
}

export function fileInput(label = "پیوست (PDF، PNG یا JPEG، حداکثر ۱۰ مگابایت)") {
  return (
    <label className="flex flex-col gap-1.5 text-sm font-medium">
      {label}
      <input type="file" name="file" accept="application/pdf,image/png,image/jpeg" />
    </label>
  );
}

function TicketThread({
  tenant,
  id,
  onBack,
}: {
  tenant: SupportScope;
  id: string;
  onBack: () => void;
}) {
  const base = BASE[tenant];
  const opts = OPTS[tenant];
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["tickets", tenant, id],
    queryFn: () => api<TicketDetail>(`${base}/support/tickets/${id}`, opts),
  });
  const done = () => qc.invalidateQueries({ queryKey: ["tickets", tenant] });
  const reply = useMutation({
    mutationFn: (fd: FormData) =>
      api<TicketDetail>(`${base}/support/tickets/${id}/messages`, {
        method: "POST",
        body: fd,
        ...opts,
      }),
    onSuccess: done,
  });
  const close = useMutation({
    mutationFn: () =>
      api<Ticket>(`${base}/support/tickets/${id}/close`, { method: "POST", ...opts }),
    onSuccess: done,
  });
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    reply.mutate(formData(form), { onSuccess: () => form.reset() });
  };
  if (q.isPending) return <Skeleton className="h-40" />;
  if (q.error) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />;
  const t = q.data;
  const st = TICKET_STATUS[t.status];
  return (
    <Card>
      <CardHeader
        title={t.subject}
        description={`${t.reference} · ثبت ${formatJalaliDateTime(t.created_at)}`}
      />
      <CardBody>
        <div className="mb-4 flex flex-wrap items-center gap-2">
          {st ? <Badge tone={st.tone}>{st.label}</Badge> : null}
          <Badge tone={TICKET_PRIORITY[t.priority]?.tone ?? "neutral"}>
            اولویت {TICKET_PRIORITY[t.priority]?.label ?? t.priority}
          </Badge>
          <Button size="sm" variant="ghost" onClick={onBack}>
            بازگشت به فهرست
          </Button>
        </div>
        <ul className="flex flex-col gap-3">
          {t.messages.map((m) => (
            <li
              key={m.id}
              className={`rounded-lg border p-3 text-sm ${
                m.author_side === "requester" ? "border-border" : "border-primary/30 bg-primary/5"
              }`}
            >
              <div className="text-fg-muted mb-1 text-xs">
                {m.author_side === "requester" ? (m.author_name ?? "شما") : "پشتیبانی تراول‌نت"} ·{" "}
                {formatJalaliDateTime(m.created_at)}
              </div>
              <p className="whitespace-pre-wrap">{m.body}</p>
              {m.file_name ? (
                <button
                  type="button"
                  className="text-primary mt-2 text-xs underline"
                  onClick={() =>
                    downloadFile(
                      `${base}/support/tickets/${t.id}/messages/${m.id}/attachment`,
                      m.file_name ?? "file",
                      opts,
                    )
                  }
                >
                  دریافت پیوست: {m.file_name}
                </button>
              ) : null}
            </li>
          ))}
        </ul>
        {t.status !== "closed" ? (
          <form onSubmit={submit} className="mt-4 flex flex-col gap-3">
            {textarea("body", "پاسخ شما")}
            {fileInput()}
            <div className="flex gap-2">
              <Button type="submit" loading={reply.isPending}>
                ارسال پاسخ
              </Button>
              <Button
                type="button"
                variant="outline"
                loading={close.isPending}
                onClick={() => close.mutate()}
              >
                بستن تیکت
              </Button>
            </div>
            {reply.error || close.error ? (
              <ErrorState message={errorMessage(reply.error ?? close.error)} />
            ) : null}
          </form>
        ) : (
          <p className="text-fg-muted mt-4 text-sm">این تیکت بسته شده است.</p>
        )}
      </CardBody>
    </Card>
  );
}

export function TicketsView({ tenant }: { tenant: SupportScope }) {
  const base = BASE[tenant];
  const opts = OPTS[tenant];
  const qc = useQueryClient();
  const [selected, setSelected] = useState<string | null>(null);
  const [status, setStatus] = useState("");
  const list = useQuery({
    queryKey: ["tickets", tenant, "list", status],
    queryFn: () =>
      api<Page<Ticket>>(
        `${base}/support/tickets?page_size=50${status ? `&status=${status}` : ""}`,
        opts,
      ),
  });
  const create = useMutation({
    mutationFn: (fd: FormData) =>
      api<TicketDetail>(`${base}/support/tickets`, { method: "POST", body: fd, ...opts }),
    onSuccess: (t) => {
      void qc.invalidateQueries({ queryKey: ["tickets", tenant] });
      setSelected(t.id);
    },
  });
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    create.mutate(formData(e.currentTarget));
  };

  if (selected)
    return <TicketThread tenant={tenant} id={selected} onBack={() => setSelected(null)} />;

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
      <Card>
        <CardHeader title="تیکت‌های پشتیبانی" />
        <div className="px-5 pb-3">
          <Select
            label="وضعیت"
            value={status}
            onChange={(e) => setStatus(e.target.value)}
            placeholder="همه"
            options={Object.entries(TICKET_STATUS).map(([value, v]) => ({
              value,
              label: v.label,
            }))}
          />
        </div>
        {list.isPending ? (
          <Skeleton className="m-5 h-32" />
        ) : list.error ? (
          <div className="p-5">
            <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />
          </div>
        ) : list.data.items.length === 0 ? (
          <EmptyState title="تیکتی ثبت نشده است" />
        ) : (
          <ul className="divide-border divide-y text-sm">
            {list.data.items.map((t) => {
              const st = TICKET_STATUS[t.status];
              return (
                <li key={t.id}>
                  <button
                    type="button"
                    onClick={() => setSelected(t.id)}
                    className="hover:bg-surface-muted flex w-full flex-wrap items-center justify-between gap-2 px-5 py-3 text-start"
                  >
                    <span>
                      <span className="font-medium">{t.subject}</span>
                      <span className="text-fg-muted block text-xs">
                        <span className="ltr inline-block">{t.reference}</span> · آخرین پیام{" "}
                        {formatJalaliDateTime(t.last_message_at)}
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

      <Card>
        <CardHeader
          title="تیکت جدید"
          description="کارشناسان پشتیبانی تراول‌نت در مهلت متناسب با اولویت پاسخ می‌دهند."
        />
        <CardBody>
          <form onSubmit={submit} className="flex flex-col gap-3">
            <Field label="موضوع" name="subject" required minLength={3} maxLength={200} />
            <Select label="دسته" name="category" options={TICKET_CATEGORIES} defaultValue="other" />
            <Select label="اولویت" name="priority" options={PRIORITIES} defaultValue="normal" />
            {textarea("body", "شرح درخواست")}
            {fileInput()}
            <div>
              <Button type="submit" loading={create.isPending}>
                ثبت تیکت
              </Button>
            </div>
            {create.error ? <ErrorState message={errorMessage(create.error)} /> : null}
          </form>
        </CardBody>
      </Card>
    </div>
  );
}

const OPEN = ["open", "under_review"];
const reasonLabel = (r: string) => DISPUTE_REASONS.find((x) => x.value === r)?.label ?? r;

function DisputeDetailCard({
  tenant,
  id,
  onBack,
}: {
  tenant: SupportScope;
  id: string;
  onBack: () => void;
}) {
  const base = BASE[tenant];
  const opts = OPTS[tenant];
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
  const bookingHref = BOOKING_HREF[tenant](d.booking_id);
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

export function DisputesView({ tenant }: { tenant: SupportScope }) {
  const base = BASE[tenant];
  const opts = OPTS[tenant];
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
          tenant !== "supplier"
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

/** Buyer-side form to dispute a paid booking. The platform decides; nothing is refunded here. */
export function OpenDispute({
  booking,
  tenant,
}: {
  booking: { id: string; paid_amount: number; refunded_amount: number; currency: string };
  tenant: "agency" | "customer";
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const refundable = booking.paid_amount - booking.refunded_amount;
  const create = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api<DisputeDetail>(`${BASE[tenant]}/bookings/${booking.id}/disputes`, {
        method: "POST",
        body,
        ...OPTS[tenant],
      }),
    onSuccess: () => router.push(tenant === "agency" ? "/disputes" : "/account/disputes"),
  });
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    let rial: bigint;
    try {
      rial = parseIrrInput(String(f.get("amount") ?? "").trim(), "IRT");
    } catch {
      setFormError("مبلغ را به عدد صحیح (تومان) وارد کنید.");
      return;
    }
    if (rial <= 0n || rial > BigInt(refundable)) {
      setFormError("مبلغ باید بیشتر از صفر و حداکثر برابر مبلغ قابل اعتراض باشد.");
      return;
    }
    setFormError(null);
    create.mutate({
      reason: f.get("reason"),
      description: f.get("description"),
      claimed_amount: Number(rial),
    });
  };
  if (!open)
    return (
      <div>
        <Button variant="outline" onClick={() => setOpen(true)}>
          ثبت اعتراض…
        </Button>
      </div>
    );
  return (
    <form onSubmit={submit} className="border-border flex flex-col gap-3 rounded-md border p-4">
      <p className="text-fg-muted text-sm">
        حداکثر مبلغ قابل اعتراض: {formatMoney({ amount: refundable, currency: booking.currency })}.
        تأمین‌کننده امکان پاسخ دارد و رأی نهایی با تراول‌نت است.
      </p>
      <Select label="علت" name="reason" options={DISPUTE_REASONS} defaultValue="quality" />
      {textarea("description", "شرح اعتراض (حداقل ۱۰ حرف)")}
      <Field
        label="مبلغ درخواستی (تومان)"
        name="amount"
        inputMode="numeric"
        ltr
        error={formError ?? undefined}
      />
      <div className="flex gap-2">
        <Button type="submit" loading={create.isPending}>
          ثبت اعتراض
        </Button>
        <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
          انصراف
        </Button>
      </div>
      {create.error ? <ErrorState message={errorMessage(create.error)} /> : null}
    </form>
  );
}
