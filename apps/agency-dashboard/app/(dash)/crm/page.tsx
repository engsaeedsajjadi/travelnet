"use client";

import { formatJalaliDateTime } from "@travelnet/shared";
import {
  Badge,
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
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { parseTags } from "@/lib/phase7";
import type { CrmTask, CustomerDetail, Customer, Page } from "@/lib/types";

const SOURCES = [
  { value: "walk_in", label: "مراجعه حضوری" },
  { value: "phone", label: "تماس تلفنی" },
  { value: "web", label: "وب‌سایت" },
  { value: "referral", label: "معرفی" },
  { value: "social", label: "شبکه‌های اجتماعی" },
  { value: "other", label: "سایر" },
];

function Tasks() {
  const qc = useQueryClient();
  const tasks = useQuery({
    queryKey: ["crm", "tasks"],
    queryFn: () => api<CrmTask[]>("/agencies/current/crm/tasks?mine=true", { agency: true }),
  });
  const done = useMutation({
    mutationFn: (id: string) =>
      api(`/agencies/current/crm/tasks/${id}/done`, { method: "POST", agency: true }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["crm"] }),
  });
  return (
    <Card>
      <CardHeader title="کارهای پیگیری من" />
      {tasks.isPending ? (
        <Skeleton className="m-5 h-20" />
      ) : tasks.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(tasks.error)} />
        </div>
      ) : tasks.data.length === 0 ? (
        <EmptyState title="کار بازی ندارید" />
      ) : (
        <ul className="divide-border divide-y text-sm">
          {tasks.data.map((t) => {
            const late = t.due_at && new Date(t.due_at) < new Date();
            return (
              <li
                key={t.id}
                className="flex flex-wrap items-center justify-between gap-2 px-5 py-3"
              >
                <span>
                  {t.body}
                  <span className="text-fg-muted block text-xs">
                    <Link className="text-primary underline" href={`/crm/${t.customer_id}`}>
                      {t.customer_name}
                    </Link>
                    {t.due_at ? (
                      <span className={late ? "text-danger" : ""}>
                        {" "}
                        · مهلت {formatJalaliDateTime(t.due_at)}
                      </span>
                    ) : null}
                  </span>
                </span>
                <Button size="sm" variant="outline" onClick={() => done.mutate(t.id)}>
                  انجام شد
                </Button>
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}

export default function CrmPage() {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const params = new URLSearchParams({ page_size: "50" });
  if (q.trim()) params.set("q", q.trim());
  if (status) params.set("status", status);
  const list = useQuery({
    queryKey: ["crm", "customers", q, status],
    queryFn: () =>
      api<Page<Customer>>(`/agencies/current/crm/customers?${params}`, { agency: true }),
  });
  const create = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api<CustomerDetail>("/agencies/current/crm/customers", {
        method: "POST",
        body,
        agency: true,
      }),
    onSuccess: (c) => router.push(`/crm/${c.id}`),
  });
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const s = (k: string) => String(f.get(k) ?? "").trim() || null;
    create.mutate({
      kind: s("kind") ?? "person",
      name: s("name"),
      mobile: s("mobile"),
      email: s("email"),
      national_id: s("national_id"),
      city: s("city"),
      source: s("source") ?? "other",
      tags: parseTags(String(f.get("tags") ?? "")),
    });
  };

  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
        <Card>
          <CardHeader
            title="مشتریان"
            description="مشتریان و شرکت‌های طرف قرارداد آژانس شما؛ فقط کارکنان همین آژانس آن‌ها را می‌بینند."
          />
          <div className="grid gap-3 px-5 pb-3 sm:grid-cols-2">
            <Field
              label="جستجو (نام، موبایل، ایمیل)"
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
            <Select
              label="وضعیت"
              value={status}
              onChange={(e) => setStatus(e.target.value)}
              placeholder="همه"
              options={Object.entries(CUSTOMER_STATUS).map(([value, v]) => ({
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
            <EmptyState title="مشتری‌ای پیدا نشد" />
          ) : (
            <ul className="divide-border divide-y text-sm">
              {list.data.items.map((c) => {
                const st = CUSTOMER_STATUS[c.status];
                return (
                  <li key={c.id}>
                    <Link
                      href={`/crm/${c.id}`}
                      className="hover:bg-surface-muted flex flex-wrap items-center justify-between gap-2 px-5 py-3"
                    >
                      <span>
                        <span className="font-medium">{c.name}</span>
                        <span className="text-fg-muted block text-xs">
                          {c.mobile ? <span className="ltr inline-block">{c.mobile}</span> : null}
                          {c.assignee?.full_name ? ` · مسئول: ${c.assignee.full_name}` : ""}
                          {c.tags.length ? ` · ${c.tags.join("، ")}` : ""}
                        </span>
                      </span>
                      {st ? <Badge tone={st.tone}>{st.label}</Badge> : null}
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>

        <Card>
          <CardHeader title="مشتری جدید" />
          <CardBody>
            <form onSubmit={submit} className="flex flex-col gap-3">
              <Select
                label="نوع"
                name="kind"
                defaultValue="person"
                options={[
                  { value: "person", label: "شخص" },
                  { value: "company", label: "شرکت" },
                ]}
              />
              <Field label="نام" name="name" required minLength={2} maxLength={160} />
              <Field label="موبایل" name="mobile" inputMode="tel" ltr />
              <Field label="ایمیل" name="email" type="email" ltr />
              <Field
                label="کد ملی"
                name="national_id"
                inputMode="numeric"
                ltr
                hint="رمزنگاری‌شده ذخیره می‌شود و هر مشاهده ثبت می‌گردد."
              />
              <Field label="شهر" name="city" />
              <Select label="منبع آشنایی" name="source" defaultValue="other" options={SOURCES} />
              <Field label="برچسب‌ها (با ویرگول جدا کنید)" name="tags" />
              <div>
                <Button type="submit" loading={create.isPending}>
                  ثبت مشتری
                </Button>
              </div>
              {create.error ? <ErrorState message={errorMessage(create.error)} /> : null}
            </form>
          </CardBody>
        </Card>
      </div>
      <Tasks />
    </div>
  );
}
