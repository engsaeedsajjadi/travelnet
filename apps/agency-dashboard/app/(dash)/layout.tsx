"use client";

import { isApiError } from "@travelnet/contracts";
import { AGENCY_STATUS, Badge, Skeleton } from "@travelnet/ui";
import { DashboardShell, type NavItem } from "@travelnet/ui/app";
import { Building, GitBranch, LayoutDashboard, Package, ScrollText, Users } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { useCurrentAgency } from "@/lib/use-agency";

const NAV: NavItem[] = [
  { href: "/", label: "نمای کلی", icon: LayoutDashboard },
  { href: "/settings", label: "پروفایل آژانس", icon: Building },
  { href: "/branches", label: "شعب", icon: GitBranch },
  { href: "/team", label: "کارکنان و نقش‌ها", icon: Users },
  { href: "/audit", label: "گزارش فعالیت‌ها", icon: ScrollText },
  { href: "/supplier", label: "پنل تأمین‌کننده", icon: Package },
];

export default function DashLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const agency = useCurrentAgency();
  useEffect(() => {
    const e = agency.error;
    if (isApiError(e) && e.status === 401) router.replace("/login");
    if (isApiError(e) && e.code === "not_a_member") router.replace("/onboarding");
  }, [agency.error, router]);
  const status = agency.data ? AGENCY_STATUS[agency.data.status] : undefined;
  return (
    <DashboardShell
      nav={NAV}
      title={agency.data?.name_fa ?? "پنل آژانس"}
      headerExtra={status ? <Badge tone={status.tone}>{status.label}</Badge> : null}
    >
      {agency.data ? children : <Skeleton className="h-40" />}
    </DashboardShell>
  );
}
