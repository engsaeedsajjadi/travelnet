"use client";

import { Button, Card, CardBody, CardHeader, ErrorState, Field, Logo, Select } from "@travelnet/ui";
import { api, errorMessage, setSelectedSupplier } from "@travelnet/ui/app";
import { SERVICE_LABELS } from "@travelnet/ui";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { SUPPLIER_KINDS, type Province, type Supplier } from "@/lib/types";

type Mode = "off" | "request" | "instant";

export default function SupplierRegisterPage() {
  const router = useRouter();
  const provinces = useQuery({
    queryKey: ["reference", "provinces"],
    queryFn: () => api<Province[]>("/reference/provinces"),
  });
  const [form, setForm] = useState({
    kind: "hotel",
    name_fa: "",
    slug: "",
    legal_name: "",
    national_id: "",
    license_number: "",
    province_code: "",
    phone: "",
  });
  const [caps, setCaps] = useState<Record<string, Mode>>({ hotel: "request" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof form) => (e: { target: { value: string } }) =>
    setForm({ ...form, [k]: e.target.value });

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const body = {
        ...Object.fromEntries(Object.entries(form).filter(([, v]) => v.trim())),
        capabilities: Object.entries(caps)
          .filter(([, m]) => m !== "off")
          .map(([service_type, booking_mode]) => ({ service_type, booking_mode })),
      };
      const s = await api<Supplier>("/suppliers", { method: "POST", body });
      setSelectedSupplier(s.id);
      router.replace("/supplier");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="mx-auto flex max-w-2xl flex-col gap-6 px-4 py-10">
      <Logo />
      <Card>
        <CardHeader
          title="ثبت‌نام تأمین‌کننده"
          description="هتل‌ها، ایرلاین‌ها، شرکت‌های ریلی و مسافربری، تورگردان‌ها و ارائه‌دهندگان ترانسفر. پس از ثبت، مدارک شما توسط تراول‌نت بررسی می‌شود."
        />
        <CardBody>
          <form onSubmit={submit} className="grid gap-4 md:grid-cols-2">
            {error ? (
              <div className="md:col-span-2">
                <ErrorState message={error} />
              </div>
            ) : null}
            <Select
              label="نوع تأمین‌کننده"
              value={form.kind}
              onChange={set("kind")}
              options={Object.entries(SUPPLIER_KINDS)
                .filter(([k]) => k !== "agency")
                .map(([value, label]) => ({ value, label }))}
            />
            <Field
              label="نام تجاری"
              required
              minLength={2}
              value={form.name_fa}
              onChange={set("name_fa")}
            />
            <Field
              label="شناسه یکتا (انگلیسی)"
              ltr
              required
              pattern="[a-z0-9][a-z0-9-]{1,78}[a-z0-9]"
              hint="حروف کوچک انگلیسی، عدد و خط تیره"
              value={form.slug}
              onChange={set("slug")}
            />
            <Field
              label="نام حقوقی"
              required
              minLength={2}
              value={form.legal_name}
              onChange={set("legal_name")}
            />
            <Field
              label="شناسه ملی (۱۱ رقم)"
              ltr
              pattern="[0-9]{11}"
              value={form.national_id}
              onChange={set("national_id")}
            />
            <Field
              label="شماره مجوز"
              ltr
              value={form.license_number}
              onChange={set("license_number")}
            />
            <Select
              label="استان"
              value={form.province_code}
              onChange={set("province_code")}
              placeholder="انتخاب کنید"
              options={(provinces.data ?? []).map((p) => ({ value: p.code, label: p.name_fa }))}
            />
            <Field label="تلفن" ltr value={form.phone} onChange={set("phone")} />
            <fieldset className="border-border flex flex-col gap-2 rounded-md border p-3 md:col-span-2">
              <legend className="px-1 text-sm font-medium">خدمات قابل ارائه</legend>
              {Object.entries(SERVICE_LABELS).map(([k, label]) => (
                <div key={k} className="flex items-center justify-between gap-3 text-sm">
                  <span>{label}</span>
                  <select
                    aria-label={`نحوه رزرو ${label}`}
                    value={caps[k] ?? "off"}
                    onChange={(e) => setCaps({ ...caps, [k]: e.target.value as Mode })}
                    className="border-border bg-surface h-9 rounded-md border px-2"
                  >
                    <option value="off">ارائه نمی‌شود</option>
                    <option value="request">رزرو درخواستی (با تأیید شما)</option>
                    <option value="instant">رزرو آنی</option>
                  </select>
                </div>
              ))}
            </fieldset>
            <Button type="submit" loading={busy} className="md:col-span-2">
              ثبت و ادامه
            </Button>
          </form>
        </CardBody>
      </Card>
    </main>
  );
}
