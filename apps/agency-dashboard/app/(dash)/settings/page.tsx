"use client";

import { Badge, Button, Card, CardBody, CardHeader, ErrorState, Field } from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import type { Agency } from "@/lib/types";
import { useCurrentAgency } from "@/lib/use-agency";

const FIELDS = [
  ["name_fa", "نام تجاری"],
  ["name_en", "نام انگلیسی", true],
  ["city", "شهر"],
  ["phone", "تلفن", true],
  ["website", "وب‌سایت", true],
  ["address", "نشانی"],
] as const;
const LEGAL = [
  ["legal_name", "نام حقوقی"],
  ["national_id", "شناسه ملی", true],
  ["registration_number", "شماره ثبت", true],
  ["license_number", "شماره مجوز", true],
] as const;

export default function SettingsPage() {
  const agency = useCurrentAgency();
  if (!agency.data) return null;
  return <SettingsForm key={agency.data.id + agency.data.status} agency={agency.data} />;
}

function SettingsForm({ agency }: { agency: Agency }) {
  const qc = useQueryClient();
  const locked = agency.status === "verified";
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      [...FIELDS, ...LEGAL].map(([k]) => [k, (agency[k as keyof Agency] as string | null) ?? ""]),
    ),
  );
  const save = useMutation({
    mutationFn: () => {
      const keys = [...FIELDS, ...(locked ? [] : LEGAL)].map(([k]) => k as string);
      const body = Object.fromEntries(
        keys.filter((k) => values[k]?.trim()).map((k) => [k, values[k]!.trim()]),
      );
      return api<Agency>("/agencies/current", { method: "PATCH", agency: true, body });
    },
    onSuccess: (a) => qc.setQueryData(["agency", "current"], a),
  });
  const resubmit = useMutation({
    mutationFn: () => api<Agency>("/agencies/current/resubmit", { method: "POST", agency: true }),
    onSuccess: (a) => qc.setQueryData(["agency", "current"], a),
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };
  const input = ([k, label, ltr]: readonly [string, string, boolean?], disabled = false) => (
    <Field
      key={k}
      label={label}
      ltr={ltr}
      disabled={disabled}
      value={values[k] ?? ""}
      onChange={(e) => setValues({ ...values, [k]: e.target.value })}
    />
  );
  return (
    <form onSubmit={submit} className="grid gap-6">
      {save.error ? <ErrorState message={errorMessage(save.error)} /> : null}
      <Card>
        <CardHeader title="پروفایل آژانس" />
        <CardBody className="grid gap-4 md:grid-cols-2">{FIELDS.map((f) => input(f))}</CardBody>
      </Card>
      <Card>
        <CardHeader
          title="اطلاعات حقوقی"
          description={
            locked ? "پس از احراز، تغییر اطلاعات حقوقی فقط از طریق پشتیبانی ممکن است." : undefined
          }
        />
        <CardBody className="grid gap-4 md:grid-cols-2">
          {LEGAL.map((f) => input(f, locked))}
        </CardBody>
      </Card>
      <div className="flex items-center gap-3">
        <Button type="submit" loading={save.isPending}>
          ذخیره تغییرات
        </Button>
        {save.isSuccess ? <Badge tone="success">ذخیره شد</Badge> : null}
        {agency.status === "rejected" ? (
          <Button
            type="button"
            variant="outline"
            loading={resubmit.isPending}
            onClick={() => resubmit.mutate()}
          >
            ارسال مجدد برای احراز
          </Button>
        ) : null}
      </div>
    </form>
  );
}
