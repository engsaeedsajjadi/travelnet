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
  Select,
  Skeleton,
  TICKET_PRIORITY,
  TICKET_STATUS,
} from "@travelnet/ui";
import { api, downloadFile, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import type { Page, Ticket, TicketDetail } from "@/lib/types";

const SIDE: Record<string, string> = {
  agency: "آژانس",
  supplier: "تأمین‌کننده",
  customer: "مسافر",
};
const SLA: Record<string, { label: string; tone: "neutral" | "warning" | "danger" }> = {
  ok: { label: "در مهلت", tone: "neutral" },
  met: { label: "در مهلت انجام شد", tone: "neutral" },
  at_risk: { label: "نزدیک مهلت", tone: "warning" },
  breached: { label: "مهلت گذشته", tone: "danger" },
};
const options = (m: Record<string, { label: string }>) =>
  Object.entries(m).map(([value, v]) => ({ value, label: v.label }));

function TicketPanel({ id, onBack }: { id: string; onBack: () => void }) {
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["admin", "tickets", id],
    queryFn: () => api<TicketDetail>(`/admin/support/tickets/${id}`),
  });
  const done = () => qc.invalidateQueries({ queryKey: ["admin", "tickets"] });
  const reply = useMutation({
    mutationFn: (fd: FormData) =>
      api<TicketDetail>(`/admin/support/tickets/${id}/messages`, { method: "POST", body: fd }),
    onSuccess: done,
  });
  const update = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api<TicketDetail>(`/admin/support/tickets/${id}`, {
        method: "PATCH",
        body: { version: q.data?.version, ...body },
      }),
    onSuccess: done,
  });
  if (q.isPending) return <Skeleton className="h-40" />;
  if (q.error) return <ErrorState message={errorMessage(q.error)} onRetry={() => q.refetch()} />;
  const t = q.data;
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const fd = new FormData(form);
    const f = fd.get("file");
    if (f instanceof File && !f.name) fd.delete("file");
    fd.set("internal", fd.get("internal") ? "true" : "false");
    reply.mutate(fd, { onSuccess: () => form.reset() });
  };
  const sla = SLA[t.sla_state];
  return (
    <Card>
      <CardHeader
        title={t.subject}
        description={`${t.reference} · ${SIDE[t.requester_side] ?? t.requester_side}: ${
          t.requester_name ?? "—"
        } · ثبت ${formatJalaliDateTime(t.created_at)}`}
      />
      <CardBody>
        <div className="mb-4 flex flex-wrap items-end gap-3">
          <div className="w-44">
            <Select
              label="وضعیت"
              value={t.status}
              onChange={(e) => update.mutate({ status: e.target.value })}
              options={options(TICKET_STATUS)}
            />
          </div>
          <div className="w-36">
            <Select
              label="اولویت"
              value={t.priority}
              onChange={(e) => update.mutate({ priority: e.target.value })}
              options={options(TICKET_PRIORITY)}
            />
          </div>
          {sla ? <Badge tone={sla.tone}>{sla.label}</Badge> : null}
          <span className="text-fg-muted text-xs">
            مهلت پاسخ اول {formatJalaliDateTime(t.first_response_due_at)} · مهلت حل{" "}
            {formatJalaliDateTime(t.resolution_due_at)}
          </span>
          <Button size="sm" variant="ghost" onClick={onBack}>
            بازگشت به صف
          </Button>
        </div>
        <ul className="flex flex-col gap-3">
          {t.messages.map((m) => (
            <li
              key={m.id}
              className={`rounded-lg border p-3 text-sm ${
                m.internal
                  ? "border-warning/40 bg-warning/10"
                  : m.author_side === "platform"
                    ? "border-primary/30 bg-primary/5"
                    : "border-border"
              }`}
            >
              <div className="text-fg-muted mb-1 text-xs">
                {m.internal ? "یادداشت داخلی · " : ""}
                {m.author_name ??
                  (m.author_side === "platform" ? "پشتیبانی" : "درخواست‌کننده")} ·{" "}
                {formatJalaliDateTime(m.created_at)}
              </div>
              <p className="whitespace-pre-wrap">{m.body}</p>
              {m.file_name ? (
                <button
                  type="button"
                  className="text-primary mt-2 text-xs underline"
                  onClick={() =>
                    downloadFile(
                      `/admin/support/tickets/${t.id}/messages/${m.id}/attachment`,
                      m.file_name ?? "file",
                    )
                  }
                >
                  دریافت پیوست: {m.file_name}
                </button>
              ) : null}
            </li>
          ))}
        </ul>
        <form onSubmit={submit} className="mt-4 flex flex-col gap-3">
          <label className="flex flex-col gap-1.5 text-sm font-medium">
            پاسخ
            <textarea
              name="body"
              required
              rows={4}
              className="border-border bg-surface rounded-md border px-3 py-2 text-sm font-normal"
            />
          </label>
          <input type="file" name="file" accept="application/pdf,image/png,image/jpeg" />
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" name="internal" /> یادداشت داخلی (برای درخواست‌کننده نمایش داده
            نمی‌شود)
          </label>
          <div>
            <Button type="submit" loading={reply.isPending}>
              ارسال
            </Button>
          </div>
          {reply.error || update.error ? (
            <ErrorState message={errorMessage(reply.error ?? update.error)} />
          ) : null}
        </form>
      </CardBody>
    </Card>
  );
}

export default function SupportQueuePage() {
  const [selected, setSelected] = useState<string | null>(null);
  const [status, setStatus] = useState("open");
  const [priority, setPriority] = useState("");
  const params = new URLSearchParams({ page_size: "50" });
  if (status) params.set("status", status);
  if (priority) params.set("priority", priority);
  const list = useQuery({
    queryKey: ["admin", "tickets", "list", status, priority],
    queryFn: () => api<Page<Ticket>>(`/admin/support/tickets?${params}`),
  });
  if (selected) return <TicketPanel id={selected} onBack={() => setSelected(null)} />;
  return (
    <Card>
      <CardHeader title="صف پشتیبانی" description="تیکت‌های آژانس‌ها، تأمین‌کنندگان و مسافران." />
      <div className="grid gap-3 px-5 pb-3 sm:grid-cols-2">
        <Select
          label="وضعیت"
          value={status}
          placeholder="همه"
          onChange={(e) => setStatus(e.target.value)}
          options={options(TICKET_STATUS)}
        />
        <Select
          label="اولویت"
          value={priority}
          placeholder="همه"
          onChange={(e) => setPriority(e.target.value)}
          options={options(TICKET_PRIORITY)}
        />
      </div>
      {list.isPending ? (
        <Skeleton className="m-5 h-32" />
      ) : list.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />
        </div>
      ) : list.data.items.length === 0 ? (
        <EmptyState title="تیکتی در این صف نیست" />
      ) : (
        <ul className="divide-border divide-y text-sm">
          {list.data.items.map((t) => {
            const sla = SLA[t.sla_state];
            const pr = TICKET_PRIORITY[t.priority];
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
                      <span className="ltr inline-block">{t.reference}</span> ·{" "}
                      {SIDE[t.requester_side] ?? t.requester_side} · آخرین پیام{" "}
                      {formatJalaliDateTime(t.last_message_at)}
                    </span>
                  </span>
                  <span className="flex gap-2">
                    {pr ? <Badge tone={pr.tone}>{pr.label}</Badge> : null}
                    {sla ? <Badge tone={sla.tone}>{sla.label}</Badge> : null}
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
