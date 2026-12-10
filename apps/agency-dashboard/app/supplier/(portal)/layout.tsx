"use client";

import { isApiError } from "@travelnet/contracts";
import { Badge, ErrorState, Skeleton, SUPPLIER_STATUS } from "@travelnet/ui";
import { DashboardShell, errorMessage, type NavItem } from "@travelnet/ui/app";
import {
  BadgeCheck,
  Bell,
  FileQuestion,
  Gavel,
  Handshake,
  LayoutDashboard,
  LifeBuoy,
  Package,
  Plug,
  Ticket,
  Wallet,
} from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { useCurrentSupplier } from "@/lib/use-supplier";

const NAV: NavItem[] = [
  { href: "/supplier", label: "نمای کلی تأمین‌کننده", icon: LayoutDashboard, exact: true },
  { href: "/supplier/products", label: "محصولات، ظرفیت و قیمت", icon: Package },
  { href: "/supplier/bookings", label: "رزروها", icon: Ticket },
  { href: "/supplier/finance", label: "مالی و تسویه", icon: Wallet },
  { href: "/supplier/rfqs", label: "استعلام‌ها و پیشنهادها", icon: FileQuestion },
  { href: "/supplier/partnerships", label: "همکاری با آژانس‌ها", icon: Handshake },
  { href: "/supplier/disputes", label: "اعتراض‌ها", icon: Gavel },
  { href: "/supplier/support", label: "پشتیبانی", icon: LifeBuoy },
  { href: "/supplier/subscription", label: "اشتراک", icon: BadgeCheck },
  { href: "/supplier/notifications", label: "اعلان‌ها", icon: Bell },
  { href: "/supplier/connections", label: "اتصال API", icon: Plug },
];

export default function SupplierLayout({ children }: { children: ReactNode }) {
  const router = useRouter();
  const supplier = useCurrentSupplier();
  useEffect(() => {
    const e = supplier.error;
    if (isApiError(e) && e.status === 401) router.replace("/login");
    if (isApiError(e) && e.code === "not_a_member") router.replace("/supplier/register");
  }, [supplier.error, router]);
  const status = supplier.data ? SUPPLIER_STATUS[supplier.data.status] : undefined;
  return (
    <DashboardShell
      nav={NAV}
      title={supplier.data?.name_fa ?? "پنل تأمین‌کننده"}
      headerExtra={status ? <Badge tone={status.tone}>{status.label}</Badge> : null}
    >
      {supplier.data ? (
        children
      ) : supplier.error ? (
        <ErrorState message={errorMessage(supplier.error)} onRetry={() => supplier.refetch()} />
      ) : (
        <Skeleton className="h-40" />
      )}
    </DashboardShell>
  );
}
