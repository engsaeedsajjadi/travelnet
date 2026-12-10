import { Card } from "@travelnet/ui";
import type { Metadata } from "next";
import { SiteFooter, SiteHeader } from "@/components/site-header";

export const metadata: Metadata = { title: "درباره تراول‌نت" };

export default function AboutPage() {
  return (
    <>
      <SiteHeader />
      <main className="mx-auto max-w-3xl px-4 py-12">
        <Card className="p-8 leading-8">
          <h1 className="text-2xl font-extrabold">درباره تراول‌نت</h1>
          <p className="text-fg-muted mt-4">
            تراول‌نت زیرساخت مشترکی برای آژانس‌های مسافرتی، تامین‌کنندگان خدمات سفر و مسافران است:
            موجودی سفر، رزرو، همکاری تجاری میان آژانس‌ها، پرداخت و تسویه در یک سامانه یکپارچه.
          </p>
          <p className="text-fg-muted mt-4">
            این نسخه پیش‌انتشار است. خدمات رزرو تنها پس از عقد قرارداد و اتصال فنی با تامین‌کنندگان
            مجاز و تایید مراجع ذی‌صلاح فعال خواهند شد.
          </p>
        </Card>
      </main>
      <SiteFooter />
    </>
  );
}
