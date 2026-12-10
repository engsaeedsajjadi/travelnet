import { Card } from "@travelnet/ui";
import { BadgeCheck, Building2, ShieldCheck, Workflow } from "lucide-react";
import { SearchPanel } from "@/components/search-panel";
import { SiteFooter, SiteHeader } from "@/components/site-header";

const PILLARS = [
  {
    icon: Building2,
    title: "شبکه آژانس‌ها",
    text: "آژانس‌های احراز شده سراسر کشور در یک بازار مشترک.",
  },
  {
    icon: Workflow,
    title: "رزرو شفاف",
    text: "وضعیت هر رزرو مرحله به مرحله و بدون ابهام قابل پیگیری است.",
  },
  {
    icon: ShieldCheck,
    title: "امنیت و حریم خصوصی",
    text: "اطلاعات مسافران فقط در اختیار طرف‌های مجاز رزرو است.",
  },
  {
    icon: BadgeCheck,
    title: "تامین‌کنندگان معتبر",
    text: "فقط ارائه‌دهندگان دارای قرارداد و احراز هویت فعال می‌شوند.",
  },
];

export default function HomePage() {
  return (
    <>
      <SiteHeader />
      <main>
        <section className="bg-midnight-950 text-titanium-50 relative overflow-hidden pt-16 pb-28">
          <div
            aria-hidden
            className="pointer-events-none absolute inset-0 opacity-60 [background:radial-gradient(60rem_30rem_at_80%_-10%,oklch(0.5_0.12_225/.45),transparent),radial-gradient(40rem_24rem_at_0%_110%,oklch(0.45_0.08_265/.6),transparent)]"
          />
          <div className="relative mx-auto max-w-6xl px-4">
            <p className="text-glacier-300 mb-3 text-sm">شبکه ملی بازار سفر و آژانس‌های مسافرتی</p>
            <h1 className="max-w-2xl text-3xl leading-tight font-extrabold md:text-5xl">
              سفر در سراسر ایران، از یک درگاه مطمئن
            </h1>
            <p className="text-titanium-300 mt-4 max-w-xl">
              پرواز، قطار، اتوبوس، هتل، تور و ترانسفر — با پشتیبانی آژانس‌های مسافرتی احراز شده.
            </p>
          </div>
        </section>
        <div className="relative mx-auto -mt-20 max-w-6xl px-4">
          <SearchPanel />
        </div>
        <section className="mx-auto mt-20 grid max-w-6xl gap-4 px-4 sm:grid-cols-2 lg:grid-cols-4">
          {PILLARS.map((p) => (
            <Card
              key={p.title}
              className="p-5 transition-transform duration-300 hover:-translate-y-0.5"
            >
              <p.icon className="text-accent size-6" aria-hidden />
              <h2 className="mt-4 font-bold">{p.title}</h2>
              <p className="text-fg-muted mt-2 text-sm leading-7">{p.text}</p>
            </Card>
          ))}
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
