import { Logo, buttonVariants } from "@travelnet/ui";
import { ThemeToggle } from "@travelnet/ui/app";
import { UserRound } from "lucide-react";
import Link from "next/link";

export function SiteHeader() {
  return (
    <header className="border-border/60 bg-bg/80 sticky top-0 z-30 border-b backdrop-blur">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-6 px-4">
        <Link href="/" aria-label="صفحه اصلی">
          <Logo />
        </Link>
        <nav aria-label="منوی سایت" className="text-fg-muted hidden gap-5 text-sm md:flex">
          <Link href="/search?service=flight" className="hover:text-fg">
            پرواز
          </Link>
          <Link href="/search?service=train" className="hover:text-fg">
            قطار
          </Link>
          <Link href="/search?service=bus" className="hover:text-fg">
            اتوبوس
          </Link>
          <Link href="/search?service=hotel" className="hover:text-fg">
            هتل
          </Link>
          <Link href="/search?service=tour" className="hover:text-fg">
            تور
          </Link>
          <Link href="/about" className="hover:text-fg">
            درباره ما
          </Link>
        </nav>
        <div className="ms-auto flex items-center gap-2">
          <ThemeToggle />
          <Link href="/account" className={buttonVariants({ variant: "outline", size: "sm" })}>
            <UserRound className="size-4" />
            حساب کاربری
          </Link>
        </div>
      </div>
    </header>
  );
}

export function SiteFooter() {
  return (
    <footer className="border-border mt-24 border-t">
      <div className="text-fg-muted mx-auto flex max-w-6xl flex-col gap-2 px-4 py-8 text-sm md:flex-row md:justify-between">
        <span>© تراول‌نت — شبکه ملی بازار سفر</span>
        <span>نسخه پیش‌انتشار؛ فقط محصولات تأمین‌کنندگان احرازشده تراول‌نت قابل رزرو است.</span>
      </div>
    </footer>
  );
}
