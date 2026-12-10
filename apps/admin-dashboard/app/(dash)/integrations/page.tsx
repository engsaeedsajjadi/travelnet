"use client";

import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  ErrorState,
  Field,
  SandboxNotice,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import type { Integrations } from "@/lib/types";

type Status = Integrations["sms"];

const NAMES: Record<string, string> = {
  sms: "پیامک (OTP)",
  payment: "درگاه پرداخت",
  storage: "ذخیره‌سازی فایل",
};

function StatusCard({ s }: { s: Status }) {
  return (
    <Card>
      <CardHeader
        title={NAMES[s.name] ?? s.name}
        action={
          <Badge tone={s.production_ready ? "success" : "warning"}>
            {s.production_ready ? "آماده بهره‌برداری" : "پیش‌فرض / آزمایشی"}
          </Badge>
        }
      />
      <CardBody className="flex flex-col gap-1 text-sm">
        <p>
          حالت: <span className="ltr font-mono">{s.mode}</span>
        </p>
        <p className="text-fg-muted">{s.notes}</p>
      </CardBody>
    </Card>
  );
}

export default function IntegrationsPage() {
  const status = useQuery({
    queryKey: ["admin-integrations"],
    queryFn: () => api<Integrations>("/admin/integrations"),
  });
  const [mobile, setMobile] = useState("");
  const sms = useMutation({
    mutationFn: () =>
      api<{ status: string; provider: string }>("/admin/integrations/sms/test", {
        method: "POST",
        body: { mobile },
      }),
  });
  const pay = useMutation({
    mutationFn: () =>
      api<{ redirect_url: string; is_sandbox: boolean }>("/admin/integrations/payment/test", {
        method: "POST",
        body: { amount: 10_000 },
      }),
    onSuccess: (r) => window.open(r.redirect_url, "_blank", "noopener"),
  });
  const sendSms = (e: FormEvent) => {
    e.preventDefault();
    sms.mutate();
  };

  if (status.isPending) return <Skeleton className="h-40" />;
  if (status.error) return <ErrorState message={errorMessage(status.error)} />;
  const d = status.data;
  return (
    <div className="flex flex-col gap-6">
      <SandboxNotice>
        مقادیر واقعی (کلید پیامک، درگاه، کلید رمزنگاری و فضای ذخیره‌سازی) فقط از طریق متغیرهای محیطی
        سرور تنظیم می‌شوند؛ این صفحه هیچ رمزی را نمایش نمی‌دهد. راهنما: docs/integrations/README.md
      </SandboxNotice>
      <div className="grid gap-6 md:grid-cols-3">
        <StatusCard s={d.sms} />
        <StatusCard s={d.payment} />
        <StatusCard s={d.storage} />
      </div>
      <div className="grid gap-6 xl:grid-cols-3">
        <Card>
          <CardHeader
            title="آزمایش پیامک"
            description="یک کد آزمایشی با پیکربندی فعلی ارسال می‌شود."
          />
          <CardBody>
            <form onSubmit={sendSms} className="flex flex-col gap-3">
              {sms.error ? <ErrorState message={errorMessage(sms.error)} /> : null}
              {sms.data ? (
                <p className="text-success text-sm">ارسال شد ({sms.data.provider}).</p>
              ) : null}
              <Field
                label="شماره موبایل"
                ltr
                required
                value={mobile}
                onChange={(e) => setMobile(e.target.value)}
              />
              <Button type="submit" loading={sms.isPending}>
                ارسال آزمایشی
              </Button>
            </form>
          </CardBody>
        </Card>
        <Card>
          <CardHeader
            title="آزمایش درگاه"
            description="پرداخت ۱٬۰۰۰ تومانی آزمایشی؛ در حالت Sandbox هیچ پولی جابه‌جا نمی‌شود."
          />
          <CardBody className="flex flex-col gap-3">
            {pay.error ? <ErrorState message={errorMessage(pay.error)} /> : null}
            <Button onClick={() => pay.mutate()} loading={pay.isPending}>
              شروع پرداخت آزمایشی
            </Button>
          </CardBody>
        </Card>
        <Card>
          <CardHeader title="آداپتورهای تأمین‌کننده" />
          <ul className="divide-border divide-y text-sm">
            {d.travel_adapters.map((a) => (
              <li key={String(a.code)} className="flex items-center justify-between px-5 py-2">
                <span className="ltr font-mono">{String(a.code)}</span>
                <span className="flex gap-1">
                  {a.is_sandbox ? <Badge tone="warning">آزمایشی</Badge> : null}
                  <Badge tone={a.enabled ? "success" : "neutral"}>
                    {a.enabled ? "فعال" : "غیرفعال"}
                  </Badge>
                </span>
              </li>
            ))}
          </ul>
        </Card>
      </div>
    </div>
  );
}
