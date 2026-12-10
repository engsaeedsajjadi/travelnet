"use client";

import { toPersianDigits } from "@travelnet/shared";
import { Card } from "@travelnet/ui";
import { api } from "@travelnet/ui/app";
import { useQuery } from "@tanstack/react-query";
import { Building2, Clock, ShieldX, Users } from "lucide-react";
import Link from "next/link";
import type { Page } from "@/lib/types";

const count = (path: string) => () =>
  api<Page<unknown>>(`${path}${path.includes("?") ? "&" : "?"}page_size=1`).then((p) => p.total);

export default function AdminOverview() {
  const stats = [
    {
      label: "آژانس‌های در انتظار احراز",
      icon: Clock,
      q: "/admin/agencies?status=pending_verification",
      href: "/agencies?status=pending_verification",
    },
    {
      label: "آژانس‌های احراز شده",
      icon: Building2,
      q: "/admin/agencies?status=verified",
      href: "/agencies?status=verified",
    },
    {
      label: "آژانس‌های تعلیق شده",
      icon: ShieldX,
      q: "/admin/agencies?status=suspended",
      href: "/agencies?status=suspended",
    },
    { label: "کاربران", icon: Users, q: "/admin/users", href: "/users" },
  ];
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      {stats.map((s) => (
        <Stat key={s.q} {...s} />
      ))}
    </div>
  );
}

function Stat({
  label,
  icon: Icon,
  q,
  href,
}: {
  label: string;
  icon: typeof Users;
  q: string;
  href: string;
}) {
  const r = useQuery({ queryKey: ["count", q], queryFn: count(q) });
  return (
    <Link href={href}>
      <Card className="hover:shadow-float flex items-center gap-4 p-5 transition-shadow">
        <span className="bg-surface-muted text-accent grid size-11 place-items-center rounded-md">
          <Icon className="size-5" aria-hidden />
        </span>
        <div>
          <p className="text-fg-muted text-xs">{label}</p>
          <p className="mt-1 text-2xl font-extrabold">
            {r.data !== undefined ? toPersianDigits(r.data) : "…"}
          </p>
        </div>
      </Card>
    </Link>
  );
}
