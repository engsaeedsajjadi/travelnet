"use client";

import { formatJalaliDateTime } from "@travelnet/shared";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  Field,
  Select,
  Skeleton,
  TICKET_PRIORITY,
  TICKET_STATUS,
} from "@travelnet/ui";
import { api, downloadFile, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { PRIORITIES, TICKET_CATEGORIES } from "@/lib/phase7";
import type { Page, Ticket, TicketDetail } from "@/lib/types";

type Tenant = "agency" | "supplier";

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

function TicketThread({ tenant, id, onBack }: { tenant: Tenant; id: string; onBack: () => void }) {
  const base = tenant === "agency" ? "/agencies/current" : "/suppliers/current";
  const opts = tenant === "agency" ? { agency: true } : { supplier: true };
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

export function TicketsView({ tenant }: { tenant: Tenant }) {
  const base = tenant === "agency" ? "/agencies/current" : "/suppliers/current";
  const opts = tenant === "agency" ? { agency: true } : { supplier: true };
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
