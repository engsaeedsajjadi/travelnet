"use client";

import { LogOut, Menu, X } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState, type ComponentType, type ReactNode } from "react";
import { cn } from "../cn";
import { Logo } from "../components/logo";
import { authCall } from "./api";
import { ThemeToggle } from "./theme-toggle";

export interface NavItem {
  href: string;
  label: string;
  icon: ComponentType<{ className?: string }>;
  /** Highlight only on an exact path match (for section roots such as "/supplier"). */
  exact?: boolean;
}

/** Dashboard shell: right-hand sidebar (RTL), collapsible drawer on mobile. */
export function DashboardShell({
  nav,
  title,
  headerExtra,
  children,
  loginPath = "/login",
}: {
  nav: NavItem[];
  title: string;
  headerExtra?: ReactNode;
  children: ReactNode;
  loginPath?: string;
}) {
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const closeRef = useRef<HTMLButtonElement>(null);
  // Mobile drawer: focus moves into it, Escape closes it, the page behind does not scroll.
  useEffect(() => {
    if (!open) return;
    closeRef.current?.focus();
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
    };
  }, [open]);
  const logout = async () => {
    await authCall("logout").catch(() => undefined);
    window.location.href = loginPath;
  };
  const sidebar = (
    <nav aria-label="منوی اصلی" className="flex flex-col gap-1 p-3">
      {nav.map((item) => {
        const active =
          item.href === "/" || item.exact ? pathname === item.href : pathname.startsWith(item.href);
        return (
          <Link
            key={item.href}
            href={item.href}
            onClick={() => setOpen(false)}
            aria-current={active ? "page" : undefined}
            className={cn(
              "flex items-center gap-3 rounded-md px-3 py-2 text-sm transition-colors",
              active
                ? "bg-midnight-900 text-titanium-50 dark:bg-glacier-400/15 dark:text-glacier-300 font-medium"
                : "text-fg-muted hover:bg-surface-muted hover:text-fg",
            )}
          >
            <item.icon className="size-4 shrink-0" aria-hidden />
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[16rem_1fr]">
      <a
        href="#main"
        className="bg-surface text-fg focus:shadow-float sr-only z-50 rounded-md px-4 py-2 focus:not-sr-only focus:fixed focus:start-4 focus:top-4"
      >
        پرش به محتوای اصلی
      </a>
      <aside className="border-border bg-surface sticky top-0 hidden h-dvh overflow-y-auto border-e lg:block">
        <div className="border-border flex h-16 items-center border-b px-5">
          <Logo />
        </div>
        {sidebar}
      </aside>
      {open ? (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true">
          <div className="bg-midnight-950/50 absolute inset-0" onClick={() => setOpen(false)} />
          <aside className="bg-surface shadow-float absolute inset-y-0 start-0 w-72 overflow-y-auto">
            <div className="border-border flex h-16 items-center justify-between border-b px-5">
              <Logo />
              <button
                ref={closeRef}
                type="button"
                aria-label="بستن منو"
                className="hover:bg-surface-muted grid size-9 place-items-center rounded-md"
                onClick={() => setOpen(false)}
              >
                <X className="size-5" aria-hidden />
              </button>
            </div>
            {sidebar}
          </aside>
        </div>
      ) : null}
      <div className="flex min-w-0 flex-col">
        <header className="border-border bg-surface/80 sticky top-0 z-30 flex h-16 items-center gap-3 border-b px-4 backdrop-blur lg:px-8">
          <button
            type="button"
            className="hover:bg-surface-muted grid size-9 place-items-center rounded-md lg:hidden"
            aria-label="باز کردن منو"
            aria-expanded={open}
            onClick={() => setOpen(true)}
          >
            <Menu className="size-5" aria-hidden />
          </button>
          <h1 className="text-fg truncate text-sm font-bold">{title}</h1>
          <div className="ms-auto flex items-center gap-2">
            {headerExtra}
            <ThemeToggle />
            <button
              type="button"
              onClick={logout}
              aria-label="خروج"
              className="text-fg-muted hover:bg-surface-muted hover:text-fg grid size-9 place-items-center rounded-md"
            >
              <LogOut className="size-4" aria-hidden />
            </button>
          </div>
        </header>
        <main id="main" tabIndex={-1} className="flex-1 p-4 focus:outline-none lg:p-8">
          {children}
        </main>
      </div>
    </div>
  );
}
