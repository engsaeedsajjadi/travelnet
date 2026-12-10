"use client";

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
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import type { Branch } from "@/lib/types";

export default function BranchesPage() {
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: ["branches"],
    queryFn: () => api<Branch[]>("/branches", { agency: true }),
  });
  const [form, setForm] = useState({ code: "", name: "", city: "", phone: "" });
  const create = useMutation({
    mutationFn: () =>
      api<Branch>("/branches", {
        method: "POST",
        agency: true,
        body: Object.fromEntries(Object.entries(form).filter(([, v]) => v.trim())),
      }),
    onSuccess: () => {
      setForm({ code: "", name: "", city: "", phone: "" });
      void qc.invalidateQueries({ queryKey: ["branches"] });
    },
  });
  const toggle = useMutation({
    mutationFn: (b: Branch) =>
      api<Branch>(`/branches/${b.id}`, {
        method: "PATCH",
        agency: true,
        body: { is_active: !b.is_active },
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["branches"] }),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
      <Card>
        <CardHeader title="شعب آژانس" />
        {list.isPending ? (
          <CardBody>
            <Skeleton className="h-32" />
          </CardBody>
        ) : list.error ? (
          <CardBody>
            <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />
          </CardBody>
        ) : list.data.length === 0 ? (
          <EmptyState title="شعبه‌ای ثبت نشده است" />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-surface-muted text-fg-muted">
                <tr>
                  <th className="px-5 py-3 text-start font-medium">کد</th>
                  <th className="px-5 py-3 text-start font-medium">نام</th>
                  <th className="px-5 py-3 text-start font-medium">شهر</th>
                  <th className="px-5 py-3 text-start font-medium">وضعیت</th>
                  <th className="px-5 py-3" />
                </tr>
              </thead>
              <tbody className="divide-border divide-y">
                {list.data.map((b) => (
                  <tr key={b.id}>
                    <td className="ltr px-5 py-3 text-start">{b.code}</td>
                    <td className="px-5 py-3">
                      {b.name} {b.is_headquarters ? <Badge tone="info">مرکزی</Badge> : null}
                    </td>
                    <td className="px-5 py-3">{b.city ?? "—"}</td>
                    <td className="px-5 py-3">
                      <Badge tone={b.is_active ? "success" : "neutral"}>
                        {b.is_active ? "فعال" : "غیرفعال"}
                      </Badge>
                    </td>
                    <td className="px-5 py-3 text-end">
                      {!b.is_headquarters ? (
                        <Button size="sm" variant="ghost" onClick={() => toggle.mutate(b)}>
                          {b.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"}
                        </Button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <Card>
        <CardHeader title="افزودن شعبه" />
        <CardBody>
          <form onSubmit={submit} className="flex flex-col gap-3">
            {create.error ? <ErrorState message={errorMessage(create.error)} /> : null}
            <Field
              label="کد شعبه"
              ltr
              required
              pattern="[A-Za-z0-9_-]{1,32}"
              value={form.code}
              onChange={(e) => setForm({ ...form, code: e.target.value })}
            />
            <Field
              label="نام شعبه"
              required
              minLength={2}
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
            />
            <Field
              label="شهر"
              value={form.city}
              onChange={(e) => setForm({ ...form, city: e.target.value })}
            />
            <Field
              label="تلفن"
              ltr
              value={form.phone}
              onChange={(e) => setForm({ ...form, phone: e.target.value })}
            />
            <Button type="submit" loading={create.isPending}>
              ثبت شعبه
            </Button>
          </form>
        </CardBody>
      </Card>
    </div>
  );
}
