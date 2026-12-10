"use client";

import { formatJalaliDate, formatJalaliDateTime, formatMoney } from "@travelnet/shared";
import {
  Badge,
  BOOKING_STATUS,
  Button,
  Card,
  CardBody,
  CardHeader,
  CUSTOMER_STATUS,
  EmptyState,
  ErrorState,
  Field,
  Select,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { ACTIVITY_KINDS } from "@/lib/phase7";
import type { BookingSummary, CustomerDetail, Member } from "@/lib/types";

const KIND_LABEL = Object.fromEntries(ACTIVITY_KINDS.map((k) => [k.value, k.label]));

export default function CustomerPage() {
  const { id } = useParams<{ id: string }>();
  const base = `/agencies/current/crm/customers/${id}`;
  const qc = useQueryClient();
  const c = useQuery({
    queryKey: ["crm", "customer", id],
    queryFn: () => api<CustomerDetail>(base, { agency: true }),
  });
  const members = useQuery({
    queryKey: ["members"],
    queryFn: () => api<Member[]>("/agencies/current/members", { agency: true }),
  });
  const bookings = useQuery({
    queryKey: ["crm", "customer", id, "bookings"],
    queryFn: () => api<BookingSummary[]>(`${base}/bookings`, { agency: true }),
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["crm"] });
  const [nid, setNid] = useState<string | null>(null);
  const reveal = useMutation({
    mutationFn: () =>
      api<{ national_id: string }>(`${base}/national-id`, { method: "POST", agency: true }),
    onSuccess: (r) => setNid(r.national_id),
  });
  const update = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api(base, { method: "PATCH", body: { version: c.data?.version, ...body }, agency: true }),
    onSuccess: refresh,
  });
  const activity = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api(`${base}/activities`, { method: "POST", body, agency: true }),
    onSuccess: refresh,
  });
  const contact = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api(`${base}/contacts`, { method: "POST", body, agency: true }),
    onSuccess: refresh,
  });
  const removeContact = useMutation({
    mutationFn: (cid: string) => api(`${base}/contacts/${cid}`, { method: "DELETE", agency: true }),
    onSuccess: refresh,
  });
  const taskDone = useMutation({
    mutationFn: ({ aid, done }: { aid: string; done: boolean }) =>
      api(`/agencies/current/crm/tasks/${aid}/done?done=${done}`, {
        method: "POST",
        agency: true,
      }),
    onSuccess: refresh,
  });

  if (c.isPending) return <Skeleton className="h-60" />;
  if (c.error) return <ErrorState message={errorMessage(c.error)} onRetry={() => c.refetch()} />;
  const d = c.data;
  const st = CUSTOMER_STATUS[d.status];
  const err =
    reveal.error ??
    update.error ??
    activity.error ??
    contact.error ??
    removeContact.error ??
    taskDone.error;

  const addActivity = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    const due = String(f.get("due_at") ?? "");
    activity.mutate(
      {
        kind: f.get("kind"),
        body: f.get("body"),
        due_at: f.get("kind") === "task" && due ? new Date(due).toISOString() : null,
      },
      { onSuccess: () => form.reset() },
    );
  };
  const addContact = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const form = e.currentTarget;
    const f = new FormData(form);
    const s = (k: string) => String(f.get(k) ?? "").trim() || null;
    contact.mutate(
      {
        full_name: s("full_name"),
        role_title: s("role_title"),
        mobile: s("mobile"),
        email: s("email"),
      },
      { onSuccess: () => form.reset() },
    );
  };

  return (
    <div className="flex flex-col gap-6">
      <Link href="/crm" className="text-primary text-sm underline">
        بازگشت به فهرست مشتریان
      </Link>
      {err ? <ErrorState message={errorMessage(err)} /> : null}
      <Card>
        <CardHeader title={d.name} description={d.kind === "company" ? "شرکت" : "شخص"} />
        <CardBody>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            {st ? <Badge tone={st.tone}>{st.label}</Badge> : null}
            {d.tags.map((t) => (
              <Badge key={t}>{t}</Badge>
            ))}
          </div>
          <dl className="grid gap-3 text-sm sm:grid-cols-3">
            <div>
              <dt className="text-fg-muted">موبایل</dt>
              <dd className="ltr text-start">{d.mobile ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-fg-muted">ایمیل</dt>
              <dd className="ltr text-start">{d.email ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-fg-muted">شهر</dt>
              <dd>{d.city ?? "—"}</dd>
            </div>
            <div>
              <dt className="text-fg-muted">کد ملی</dt>
              <dd className="flex items-center gap-2">
                {d.national_id_last4 ? (
                  <>
                    <span className="ltr inline-block">
                      {nid ?? `******${d.national_id_last4}`}
                    </span>
                    {!nid ? (
                      <Button size="sm" variant="ghost" onClick={() => reveal.mutate()}>
                        نمایش
                      </Button>
                    ) : null}
                  </>
                ) : (
                  "—"
                )}
              </dd>
            </div>
            <div>
              <dt className="text-fg-muted">ثبت</dt>
              <dd>{formatJalaliDate(d.created_at)}</dd>
            </div>
            <div>
              <dt className="text-fg-muted">تعداد رزرو</dt>
              <dd>{d.bookings_count}</dd>
            </div>
          </dl>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <Select
              label="وضعیت"
              value={d.status}
              onChange={(e) => update.mutate({ status: e.target.value })}
              options={Object.entries(CUSTOMER_STATUS).map(([value, v]) => ({
                value,
                label: v.label,
              }))}
            />
            <Select
              label="مسئول پیگیری"
              value={d.assigned_to ?? ""}
              placeholder="بدون مسئول"
              onChange={(e) => update.mutate({ assigned_to: e.target.value || null })}
              options={(members.data ?? [])
                .filter((m) => m.status === "active")
                .map((m) => ({ value: m.user_id, label: m.full_name ?? m.mobile }))}
            />
          </div>
        </CardBody>
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader title="فعالیت‌ها و پیگیری‌ها" />
          <CardBody>
            <form onSubmit={addActivity} className="mb-4 flex flex-col gap-3">
              <Select label="نوع" name="kind" defaultValue="note" options={ACTIVITY_KINDS} />
              <Field label="شرح" name="body" required maxLength={4000} />
              <Field label="مهلت (فقط برای کار پیگیری)" name="due_at" type="datetime-local" ltr />
              <div>
                <Button type="submit" loading={activity.isPending}>
                  ثبت
                </Button>
              </div>
            </form>
            {d.activities.length === 0 ? (
              <EmptyState title="فعالیتی ثبت نشده است" />
            ) : (
              <ul className="flex flex-col gap-2 text-sm">
                {d.activities.map((a) => (
                  <li key={a.id} className="border-border rounded-md border p-2">
                    <div className="text-fg-muted flex flex-wrap items-center justify-between gap-2 text-xs">
                      <span>
                        {KIND_LABEL[a.kind] ?? a.kind} · {formatJalaliDateTime(a.created_at)}
                        {a.due_at ? ` · مهلت ${formatJalaliDateTime(a.due_at)}` : ""}
                      </span>
                      {a.kind === "task" ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => taskDone.mutate({ aid: a.id, done: !a.done_at })}
                        >
                          {a.done_at ? "بازگشایی" : "انجام شد"}
                        </Button>
                      ) : null}
                    </div>
                    <p className={a.done_at ? "line-through opacity-60" : ""}>{a.body}</p>
                  </li>
                ))}
              </ul>
            )}
          </CardBody>
        </Card>

        <div className="flex flex-col gap-6">
          <Card>
            <CardHeader title="اشخاص رابط" />
            <CardBody>
              {d.contacts.length ? (
                <ul className="mb-4 flex flex-col gap-2 text-sm">
                  {d.contacts.map((x) => (
                    <li key={x.id} className="flex items-center justify-between gap-2">
                      <span>
                        {x.full_name}
                        {x.role_title ? ` (${x.role_title})` : ""}
                        <span className="text-fg-muted ltr block text-start text-xs">
                          {[x.mobile, x.email].filter(Boolean).join(" · ")}
                        </span>
                      </span>
                      <Button size="sm" variant="ghost" onClick={() => removeContact.mutate(x.id)}>
                        حذف
                      </Button>
                    </li>
                  ))}
                </ul>
              ) : null}
              <form onSubmit={addContact} className="grid gap-3 sm:grid-cols-2">
                <Field label="نام" name="full_name" required minLength={2} />
                <Field label="سمت" name="role_title" />
                <Field label="موبایل" name="mobile" ltr />
                <Field label="ایمیل" name="email" type="email" ltr />
                <div>
                  <Button type="submit" variant="outline" loading={contact.isPending}>
                    افزودن رابط
                  </Button>
                </div>
              </form>
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              title="رزروها"
              description="رزروهایی که موبایل تماس آن‌ها با موبایل این مشتری یکی است."
            />
            {bookings.isPending ? (
              <Skeleton className="m-5 h-20" />
            ) : !bookings.data?.length ? (
              <EmptyState title="رزروی پیدا نشد" />
            ) : (
              <ul className="divide-border divide-y text-sm">
                {bookings.data.map((b) => {
                  const bs = BOOKING_STATUS[b.status];
                  return (
                    <li key={b.id}>
                      <Link
                        href={`/bookings/${b.id}`}
                        className="hover:bg-surface-muted flex flex-wrap items-center justify-between gap-2 px-5 py-3"
                      >
                        <span>
                          <span className="ltr inline-block font-medium">{b.reference}</span> ·{" "}
                          {b.title}
                        </span>
                        <span className="flex items-center gap-2">
                          {formatMoney({ amount: b.total_amount, currency: b.currency })}
                          {bs ? <Badge tone={bs.tone}>{bs.label}</Badge> : null}
                        </span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
