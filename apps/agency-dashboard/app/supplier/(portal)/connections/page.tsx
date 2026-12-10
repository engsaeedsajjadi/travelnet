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
  SandboxNotice,
  Select,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import type { Connection, ProviderAdapter } from "@/lib/types";

const STATUS: Record<
  string,
  { label: string; tone: "neutral" | "success" | "danger" | "warning" }
> = {
  unverified: { label: "بررسی نشده", tone: "warning" },
  healthy: { label: "سالم", tone: "success" },
  failing: { label: "خطا", tone: "danger" },
  disabled: { label: "غیرفعال", tone: "neutral" },
};

export default function ConnectionsPage() {
  const qc = useQueryClient();
  const adapters = useQuery({
    queryKey: ["supplier", "adapters"],
    queryFn: () => api<ProviderAdapter[]>("/suppliers/adapters", { supplier: true }),
  });
  const list = useQuery({
    queryKey: ["supplier", "connections"],
    queryFn: () => api<Connection[]>("/suppliers/current/connections", { supplier: true }),
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ["supplier", "connections"] });
  const [code, setCode] = useState("");
  const [baseUrl, setBaseUrl] = useState("");
  const [creds, setCreds] = useState<Record<string, string>>({});
  const adapter = adapters.data?.find((a) => a.code === code);

  const create = useMutation({
    mutationFn: () =>
      api<Connection>("/suppliers/current/connections", {
        method: "POST",
        supplier: true,
        body: {
          provider_code: code,
          base_url: baseUrl || undefined,
          is_sandbox: adapter?.is_sandbox ?? false,
          credentials: Object.fromEntries(Object.entries(creds).filter(([, v]) => v)),
        },
      }),
    onSuccess: () => {
      setCreds({});
      void refresh();
    },
  });
  const health = useMutation({
    mutationFn: (id: string) =>
      api<Connection>(`/suppliers/current/connections/${id}/health-check`, {
        method: "POST",
        supplier: true,
      }),
    onSettled: refresh,
  });
  const toggle = useMutation({
    mutationFn: (c: Connection) =>
      api<Connection>(`/suppliers/current/connections/${c.id}`, {
        method: "PATCH",
        supplier: true,
        body: { enabled: !c.enabled },
      }),
    onSettled: refresh,
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    create.mutate();
  };

  return (
    <div className="grid gap-6 xl:grid-cols-[1fr_24rem]">
      <Card>
        <CardHeader
          title="اتصال‌های API"
          description="اطلاعات ورود به‌صورت رمزنگاری‌شده ذخیره می‌شود و هرگز دوباره نمایش داده نمی‌شود."
        />
        {list.isPending ? (
          <CardBody>
            <Skeleton className="h-24" />
          </CardBody>
        ) : list.error ? (
          <CardBody>
            <ErrorState message={errorMessage(list.error)} />
          </CardBody>
        ) : list.data.length === 0 ? (
          <EmptyState
            title="اتصالی ثبت نشده است"
            description="اگر سامانه رزرو شما API دارد، پس از نصب آداپتور آن روی سرور تراول‌نت اینجا متصل می‌شود."
          />
        ) : (
          <ul className="divide-border divide-y text-sm">
            {list.data.map((c) => (
              <li key={c.id} className="flex flex-col gap-2 px-5 py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="ltr font-medium">{c.provider_code}</span>
                  <div className="flex gap-2">
                    {c.is_sandbox ? <Badge tone="warning">آزمایشی</Badge> : null}
                    <Badge tone={STATUS[c.status]?.tone ?? "neutral"}>
                      {STATUS[c.status]?.label ?? c.status}
                    </Badge>
                    <Badge tone={c.enabled ? "success" : "neutral"}>
                      {c.enabled ? "فعال" : "غیرفعال"}
                    </Badge>
                  </div>
                </div>
                <p className="text-fg-muted text-xs">
                  کلیدهای ذخیره‌شده: {c.credential_keys.length ? c.credential_keys.join("، ") : "—"}
                  {c.last_health_at
                    ? ` · آخرین بررسی ${formatJalaliDateTime(c.last_health_at)}`
                    : ""}
                </p>
                {c.last_error ? <p className="text-danger text-xs">{c.last_error}</p> : null}
                <div className="flex gap-2">
                  <Button
                    size="sm"
                    variant="outline"
                    loading={health.isPending && health.variables === c.id}
                    onClick={() => health.mutate(c.id)}
                  >
                    بررسی سلامت
                  </Button>
                  <Button size="sm" variant="ghost" onClick={() => toggle.mutate(c)}>
                    {c.enabled ? "غیرفعال‌سازی" : "فعال‌سازی"}
                  </Button>
                </div>
              </li>
            ))}
          </ul>
        )}
        {toggle.error ? (
          <CardBody>
            <ErrorState message={errorMessage(toggle.error)} />
          </CardBody>
        ) : null}
      </Card>

      <Card>
        <CardHeader title="اتصال جدید" />
        <CardBody>
          <form onSubmit={submit} className="flex flex-col gap-3">
            {create.error ? <ErrorState message={errorMessage(create.error)} /> : null}
            <Select
              label="آداپتور"
              required
              value={code}
              onChange={(e) => {
                setCode(e.target.value);
                setCreds({});
              }}
              placeholder="انتخاب کنید"
              options={(adapters.data ?? []).map((a) => ({ value: a.code, label: a.display_name }))}
            />
            {adapter?.is_sandbox ? (
              <SandboxNotice>
                این آداپتور داده نمایشی تولید می‌کند و ظرفیت یا رزرو واقعی ندارد.
              </SandboxNotice>
            ) : null}
            {adapter && !adapter.is_sandbox ? (
              <Field
                label="نشانی API (https)"
                ltr
                type="url"
                pattern="https://.*"
                value={baseUrl}
                onChange={(e) => setBaseUrl(e.target.value)}
              />
            ) : null}
            {(adapter?.required_credentials ?? []).map((k) => (
              <Field
                key={k}
                label={k}
                ltr
                type="password"
                autoComplete="off"
                required
                value={creds[k] ?? ""}
                onChange={(e) => setCreds({ ...creds, [k]: e.target.value })}
              />
            ))}
            <Button type="submit" disabled={!code} loading={create.isPending}>
              ثبت اتصال
            </Button>
          </form>
        </CardBody>
      </Card>
    </div>
  );
}
