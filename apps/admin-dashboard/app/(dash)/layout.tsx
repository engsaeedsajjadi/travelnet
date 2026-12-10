"use client";

import { isApiError } from "@travelnet/contracts";
import { Skeleton } from "@travelnet/ui";
import { DashboardShell, api, type NavItem } from "@travelnet/ui/app";
import { useQuery } from "@tanstack/react-query";
import {
  BadgeCheck,
  Gavel,
  Landmark,
  LifeBuoy,
  Building2,
  Factory,
  Handshake,
  LayoutDashboard,
  PackageCheck,
  Plug,
  ScrollText,
  Ticket,
  Users,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import type { User } from "@/lib/types";

const NAV: NavItem[] = [
  { href: "/", label: "نمای کلی سامانه", icon: LayoutDashboard },
  { href: "/agencies", label: "احراز آژانس‌ها", icon: Building2 },
  { href: "/suppliers", label: "تأمین‌کنندگان و قراردادها", icon: Factory },
  { href: "/catalog", label: "بررسی محصولات", icon: PackageCheck },
  { href: "/marketplace", label: "بازارگاه و استعلام‌ها", icon: Handshake },
  { href: "/bookings", label: "رزروها", icon: Ticket },
  { href: "/finance", label: "مالی و تسویه", icon: Landmark },
  { href: "/plans", label: "طرح‌ها و اشتراک‌ها", icon: BadgeCheck },
  { href: "/support", label: "صف پشتیبانی", icon: LifeBuoy },
  { href: "/disputes", label: "اعتراض‌ها", icon: Gavel },
  { href: "/integrations", label: "یکپارچه‌سازی‌ها", icon: Plug },
  { href: "/users", label: "مدیریت کاربران", icon: Users },
  { href: "/audit", label: "گزارش‌های ممیزی", icon: ScrollText },
];

export default function AdminLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<User>("/users/me") });
  // Probe an admin endpoint: refuses without platform role + MFA-verified session.
  const gate = useQuery({
    queryKey: ["admin-gate"],
    queryFn: () => api("/admin/agencies?page_size=1"),
    enabled: me.isSuccess,
  });
  useEffect(() => {
    const e = me.error ?? gate.error;
    if (isApiError(e) && (e.status === 401 || e.status === 403)) router.replace("/login");
  }, [me.error, gate.error, router]);
  return (
    <DashboardShell
      nav={NAV}
      title="مدیریت سامانه تراول‌نت"
      headerExtra={
        <span className="ltr text-fg-muted hidden text-xs sm:inline">{me.data?.mobile}</span>
      }
    >
      {gate.isSuccess ? children : <Skeleton className="h-40" />}
    </DashboardShell>
  );
}
