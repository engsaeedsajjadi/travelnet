"use client";

import { isApiError } from "@travelnet/contracts";
import { cn } from "@travelnet/ui";
import { api } from "@travelnet/ui/app";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, type ReactNode } from "react";
import { SiteFooter, SiteHeader } from "@/components/site-header";
import { loginHref } from "@/lib/next-path";

const TABS = [
  { href: "/account", label: "پروفایل", exact: true },
  { href: "/account/bookings", label: "رزروهای من" },
  { href: "/account/support", label: "پشتیبانی" },
  { href: "/account/disputes", label: "اعتراض‌ها" },
];

/** Signed-in customer area: sends anonymous visitors to login and back. */
export function AccountShell({ children }: { children: ReactNode }) {
  const router = useRouter();
  const path = usePathname();
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<{ id: string }>("/users/me") });
  useEffect(() => {
    if (isApiError(me.error) && me.error.status === 401) router.replace(loginHref(path));
  }, [me.error, router, path]);
  return (
    <>
      <SiteHeader />
      <main className="mx-auto flex max-w-5xl flex-col gap-6 px-4 py-10">
        <nav aria-label="حساب کاربری" className="border-border flex gap-1 overflow-x-auto border-b">
          {TABS.map((t) => {
            const active = t.exact ? path === t.href : path.startsWith(t.href);
            return (
              <Link
                key={t.href}
                href={t.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "-mb-px shrink-0 border-b-2 px-4 py-2 text-sm",
                  active
                    ? "border-primary text-fg font-medium"
                    : "text-fg-muted hover:text-fg border-transparent",
                )}
              >
                {t.label}
              </Link>
            );
          })}
        </nav>
        {me.isSuccess ? children : null}
      </main>
      <SiteFooter />
    </>
  );
}
