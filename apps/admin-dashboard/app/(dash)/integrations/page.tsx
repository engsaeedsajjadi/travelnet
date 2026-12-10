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
  sms: "پیامک (OTP و اعلان‌ها)",
  email: "ایمیل",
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
  const [to, setTo] = useState("");
  const email = useMutation({
    mutationFn: () =>
      api<{ status: string; provider: string }>("/admin/integrations/email/test", {
        method: "POST",
        body: { to },
      }),
  });
  const sendEmail = (e: FormEvent) => {
    e.preventDefault();
    email.mutate();
  };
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
        مقادیر واقعی (پیامک، ایمیل، درگاه، مالیات، کلید رمزنگاری و فضای ذخیره‌سازی) فقط از طریق
        متغیرهای محیطی سرور تنظیم می‌شوند؛ این صفحه هیچ رمزی را نمایش نمی‌دهد. راهنما:
        docs/integrations/README.md
      </SandboxNotice>
      <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-4">
        <StatusCard s={d.sms} />
        <StatusCard s={d.email} />
        <StatusCard s={d.payment} />
        <StatusCard s={d.storage} />
      </div>
      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader
            title="مالیات و فاکتور الکترونیکی"
            action={
              <Badge
                tone={d.tax.seller_configured && d.tax.vat_rate_bps > 0 ? "success" : "warning"}
              >
                {d.tax.seller_configured && d.tax.vat_rate_bps > 0 ? "تنظیم شده" : "پیش‌فرض"}
              </Badge>
            }
          />
          <CardBody className="flex flex-col gap-1 text-sm">
            <p>نرخ مالیات بر ارزش افزوده: {(d.tax.vat_rate_bps / 100).toLocaleString("fa-IR")}٪</p>
            <p>
              ارسال به سامانه مودیان:{" "}
              {d.tax.einvoice_mode === "export"
                ? `خروجی فایل برای حسابدار (${d.tax.pending_exports.toLocaleString("fa-IR")} در صف)`
                : "غیرفعال"}
            </p>
            <p>مشخصات فروشنده: {d.tax.seller_configured ? "ثبت شده" : "ثبت نشده"}</p>
            <p className="text-fg-muted">{d.tax.notes}</p>
          </CardBody>
        </Card>
        <Card>
          <CardHeader
            title="صف اعلان‌های پیامکی و ایمیلی"
            description="ارسال هر دقیقه توسط سرویس زمان‌بند انجام می‌شود."
          />
          <CardBody>
            <dl className="grid grid-cols-3 gap-3 text-sm sm:grid-cols-5">
              {(
                [
                  ["pending", "در صف"],
                  ["sending", "در حال ارسال"],
                  ["sent", "ارسال شده"],
                  ["skipped", "بدون گیرنده"],
                  ["failed", "ناموفق"],
                ] as const
              ).map(([k, label]) => (
                <div key={k} className="flex flex-col">
                  <dt className="text-fg-muted">{label}</dt>
                  <dd className="text-lg font-medium">
                    {(d.notifications[k] ?? 0).toLocaleString("fa-IR")}
                  </dd>
                </div>
              ))}
            </dl>
          </CardBody>
        </Card>
      </div>
      <div className="grid gap-6 md:grid-cols-2 xl:grid-cols-4">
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
            title="آزمایش ایمیل"
            description="یک ایمیل آزمایشی با پیکربندی فعلی ارسال می‌شود."
          />
          <CardBody>
            <form onSubmit={sendEmail} className="flex flex-col gap-3">
              {email.error ? <ErrorState message={errorMessage(email.error)} /> : null}
              {email.data ? (
                <p className="text-success text-sm">ارسال شد ({email.data.provider}).</p>
              ) : null}
              <Field
                label="نشانی ایمیل"
                type="email"
                ltr
                required
                value={to}
                onChange={(e) => setTo(e.target.value)}
              />
              <Button type="submit" loading={email.isPending}>
                ارسال آزمایشی
              </Button>
            </form>
          </CardBody>
        </Card>
        <Card>
          <CardHeader
            title="آزمایش درگاه"
            description={
              d.payment.mode === "sandbox"
                ? "پرداخت ۱٬۰۰۰ تومانی آزمایشی؛ در حالت Sandbox هیچ پولی جابه‌جا نمی‌شود."
                : "پرداخت ۱٬۰۰۰ تومانی با درگاه واقعی؛ مبلغ واقعاً از کارت کسر می‌شود."
            }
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
