"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { Button, Card, CardBody, CardHeader, ErrorState, Field, Logo } from "@travelnet/ui";
import { api, errorMessage, setSelectedAgency } from "@travelnet/ui/app";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { agencySchema, toAgencyPayload, type AgencyForm } from "@/lib/agency-schema";
import type { Agency } from "@/lib/types";

export default function OnboardingPage() {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const f = useForm<AgencyForm>({ resolver: zodResolver(agencySchema) });
  const submit = f.handleSubmit(async (data) => {
    setError(null);
    try {
      const agency = await api<Agency>("/agencies", {
        method: "POST",
        body: toAgencyPayload(data),
      });
      setSelectedAgency(agency.id);
      router.replace("/");
    } catch (e) {
      setError(errorMessage(e));
    }
  });
  const err = f.formState.errors;
  return (
    <main className="mx-auto flex max-w-2xl flex-col gap-6 px-4 py-10">
      <Logo />
      <Card>
        <CardHeader
          title="ثبت آژانس مسافرتی"
          description="پس از ثبت، مدارک شما توسط کارشناسان تراول‌نت بررسی و آژانس احراز می‌شود."
        />
        <CardBody>
          <form onSubmit={submit} noValidate className="grid gap-4 md:grid-cols-2">
            {error ? (
              <div className="md:col-span-2">
                <ErrorState message={error} />
              </div>
            ) : null}
            <Field
              label="نام تجاری آژانس"
              error={err.name_fa?.message}
              {...f.register("name_fa")}
            />
            <Field
              label="شناسه انگلیسی (آدرس صفحه)"
              ltr
              placeholder="my-agency"
              error={err.slug?.message}
              {...f.register("slug")}
            />
            <Field
              label="نام حقوقی شرکت"
              error={err.legal_name?.message}
              {...f.register("legal_name")}
            />
            <Field
              label="شناسه ملی شرکت"
              ltr
              inputMode="numeric"
              error={err.national_id?.message}
              {...f.register("national_id")}
            />
            <Field
              label="شماره مجوز بند ب / الف"
              ltr
              error={err.license_number?.message}
              {...f.register("license_number")}
            />
            <Field label="شهر" error={err.city?.message} {...f.register("city")} />
            <Field
              label="تلفن ثابت"
              ltr
              inputMode="tel"
              error={err.phone?.message}
              {...f.register("phone")}
            />
            <div className="md:col-span-2">
              <Button type="submit" size="lg" loading={f.formState.isSubmitting}>
                ثبت و ارسال برای احراز
              </Button>
            </div>
          </form>
        </CardBody>
      </Card>
      <p className="text-fg-muted text-center text-sm">
        هتل، ایرلاین، شرکت ریلی یا مسافربری، تورگردان یا ارائه‌دهنده ترانسفر هستید؟{" "}
        <Link href="/supplier/register" className="text-accent underline">
          ثبت‌نام تأمین‌کننده
        </Link>
      </p>
    </main>
  );
}
