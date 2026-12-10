"use client";

import { formatJalaliDate, formatMoney, toPersianDigits } from "@travelnet/shared";
import { AGENCY_STATUS, Badge, Card, CardBody, CardHeader, ErrorState } from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useQuery } from "@tanstack/react-query";
import {
  BadgeCheck,
  CalendarClock,
  Clock,
  GitBranch,
  Gavel,
  Hourglass,
  LifeBuoy,
  ListTodo,
  ShieldAlert,
  Ticket,
  Users,
  Wallet,
} from "lucide-react";
import Link from "next/link";
import { useCurrentAgency } from "@/lib/use-agency";
import type { AgencyDashboard, Branch, Member } from "@/lib/types";

export default function OverviewPage() {
  const agency = useCurrentAgency();
  const branches = useQuery({
    queryKey: ["branches"],
    queryFn: () => api<Branch[]>("/branches", { agency: true }),
  });
  const members = useQuery({
    queryKey: ["members"],
    queryFn: () => api<Member[]>("/agencies/current/members", { agency: true }),
  });
  const kpi = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api<AgencyDashboard>("/agencies/current/dashboard", { agency: true }),
    refetchInterval: 60_000,
  });
  if (!agency.data) return <ErrorState message={errorMessage(agency.error)} />;
  const a = agency.data;
  const st = AGENCY_STATUS[a.status];
  return (
    <div className="grid gap-6">
      {a.status !== "verified" ? (
        <Card className="border-warning/40 flex items-start gap-4 p-5">
          {a.status === "pending_verification" ? (
            <Clock className="text-warning mt-1 size-5" aria-hidden />
          ) : (
            <ShieldAlert className="text-danger mt-1 size-5" aria-hidden />
          )}
          <div className="text-sm leading-7">
            <p className="font-bold">
              وضعیت احراز: <Badge tone={st?.tone}>{st?.label}</Badge>
            </p>
            <p className="text-fg-muted">
              {a.status === "pending_verification"
                ? "مدارک آژانس در صف بررسی کارشناسان تراول‌نت است. تا پیش از احراز، امکانات بازار و رزرو غیرفعال است."
                : `دلیل: ${a.status_reason ?? "—"}`}
            </p>
            {a.status === "rejected" ? (
              <Link href="/settings" className="text-accent hover:underline">
                اصلاح اطلاعات و ارسال مجدد
              </Link>
            ) : null}
          </div>
        </Card>
      ) : null}
      {kpi.data ? (
        <Kpis d={kpi.data} />
      ) : kpi.error ? (
        <ErrorState message={errorMessage(kpi.error)} />
      ) : null}
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat
          icon={BadgeCheck}
          label="تاریخ احراز"
          value={a.verified_at ? formatJalaliDate(a.verified_at) : "—"}
        />
        <Stat
          icon={GitBranch}
          label="شعب فعال"
          value={
            branches.data ? toPersianDigits(branches.data.filter((b) => b.is_active).length) : "…"
          }
        />
        <Stat
          icon={Users}
          label="کارکنان فعال"
          value={
            members.data
              ? toPersianDigits(members.data.filter((m) => m.status === "active").length)
              : "…"
          }
        />
      </div>
      <Card>
        <CardHeader title="مشخصات آژانس" />
        <CardBody className="grid gap-3 text-sm sm:grid-cols-2">
          <Row k="نام حقوقی" v={a.legal_name} />
          <Row k="شناسه ملی" v={a.national_id ? toPersianDigits(a.national_id) : "—"} />
          <Row k="شماره مجوز" v={a.license_number ?? "—"} />
          <Row k="شهر" v={a.city ?? "—"} />
        </CardBody>
      </Card>
    </div>
  );
}

function Kpis({ d }: { d: AgencyDashboard }) {
  const n = (x: number) => toPersianDigits(x);
  const money = (x: number) => formatMoney({ amount: x, currency: d.currency });
  return (
    <section aria-label="آمار آژانس" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <Stat
        icon={Ticket}
        label="رزروهای این ماه"
        value={n(d.bookings.month_count)}
        hint={`تأییدشده: ${money(d.bookings.month_confirmed_amount)}`}
        href="/bookings"
      />
      <Stat
        icon={Hourglass}
        label="در انتظار تأمین‌کننده"
        value={n(d.bookings.pending_supplier)}
        hint={`تأییدشده و پرداخت‌نشده: ${n(d.bookings.unpaid_confirmed)}`}
        href="/bookings"
      />
      <Stat
        icon={CalendarClock}
        label="سفرهای ۷ روز آینده"
        value={n(d.bookings.upcoming_7d)}
        href="/bookings"
      />
      {d.wallet ? (
        <Stat
          icon={Wallet}
          label="موجودی قابل استفاده"
          value={money(d.wallet.available)}
          hint={`موجودی: ${money(d.wallet.balance)}`}
          href="/finance"
        />
      ) : null}
      <Stat
        icon={ListTodo}
        label="کارهای پیگیری من"
        value={n(d.my_open_tasks)}
        hint={d.overdue_tasks ? `${n(d.overdue_tasks)} مورد از مهلت گذشته` : undefined}
        tone={d.overdue_tasks ? "danger" : undefined}
        href="/crm"
      />
      <Stat icon={LifeBuoy} label="تیکت‌های باز" value={n(d.open_tickets)} href="/support" />
      <Stat icon={Gavel} label="اعتراض‌های فعال" value={n(d.active_disputes)} href="/disputes" />
      <Stat
        icon={BadgeCheck}
        label="اشتراک"
        value={d.subscription_plan ?? "بدون اشتراک"}
        href="/subscription"
      />
    </section>
  );
}

function Stat({
  icon: Icon,
  label,
  value,
  hint,
  href,
  tone,
}: {
  icon: typeof Users;
  label: string;
  value: string;
  hint?: string;
  href?: string;
  tone?: "danger";
}) {
  const body = (
    <Card className="hover:border-primary/40 flex h-full items-center gap-4 p-5 transition-colors">
      <span className="bg-surface-muted text-accent grid size-11 place-items-center rounded-md">
        <Icon className="size-5" aria-hidden />
      </span>
      <div>
        <p className="text-fg-muted text-xs">{label}</p>
        <p className="mt-1 text-lg font-bold">{value}</p>
        {hint ? (
          <p className={`text-xs ${tone === "danger" ? "text-danger" : "text-fg-muted"}`}>{hint}</p>
        ) : null}
      </div>
    </Card>
  );
  return href ? (
    <Link href={href} className="focus-visible:ring-ring rounded-lg focus-visible:ring-2">
      {body}
    </Link>
  ) : (
    body
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="border-border flex justify-between gap-4 border-b pb-2">
      <span className="text-fg-muted">{k}</span>
      <span className="font-medium">{v}</span>
    </div>
  );
}
