"use client";

import { formatJalaliDate, toPersianDigits } from "@travelnet/shared";
import { AGENCY_STATUS, Badge, Card, CardBody, CardHeader, ErrorState } from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useQuery } from "@tanstack/react-query";
import { BadgeCheck, Clock, GitBranch, ShieldAlert, Users } from "lucide-react";
import Link from "next/link";
import { useCurrentAgency } from "@/lib/use-agency";
import type { Branch, Member } from "@/lib/types";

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

function Stat({ icon: Icon, label, value }: { icon: typeof Users; label: string; value: string }) {
  return (
    <Card className="flex items-center gap-4 p-5">
      <span className="bg-surface-muted text-accent grid size-11 place-items-center rounded-md">
        <Icon className="size-5" aria-hidden />
      </span>
      <div>
        <p className="text-fg-muted text-xs">{label}</p>
        <p className="mt-1 text-lg font-bold">{value}</p>
      </div>
    </Card>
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
