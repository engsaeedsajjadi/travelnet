"use client";

import { isValidIrMobile, toLatinDigits } from "@travelnet/shared";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  ErrorState,
  Field,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { ROLE_LABELS, type Member } from "@/lib/types";

const STATUS: Record<string, { label: string; tone: "success" | "warning" | "neutral" }> = {
  active: { label: "فعال", tone: "success" },
  suspended: { label: "معلق", tone: "warning" },
  removed: { label: "حذف شده", tone: "neutral" },
};

export default function TeamPage() {
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: ["members"],
    queryFn: () => api<Member[]>("/agencies/current/members", { agency: true }),
  });
  const [mobile, setMobile] = useState("");
  const [role, setRole] = useState("agency_agent");
  const [mobileErr, setMobileErr] = useState<string>();
  const invalidate = () => qc.invalidateQueries({ queryKey: ["members"] });
  const add = useMutation({
    mutationFn: () =>
      api<Member>("/agencies/current/members", {
        method: "POST",
        agency: true,
        body: { mobile: toLatinDigits(mobile), role_code: role },
      }),
    onSuccess: () => {
      setMobile("");
      void invalidate();
    },
  });
  const update = useMutation({
    mutationFn: (v: { id: string; body: Record<string, string> }) =>
      api<Member>(`/agencies/current/members/${v.id}`, {
        method: "PATCH",
        agency: true,
        body: v.body,
      }),
    onSuccess: invalidate,
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!isValidIrMobile(mobile)) return setMobileErr("شماره موبایل معتبر نیست");
    setMobileErr(undefined);
    add.mutate();
  };
  return (
    <div className="grid gap-6">
      <Card>
        <CardHeader
          title="افزودن همکار"
          description="همکار با همین شماره موبایل و کد یکبارمصرف وارد پنل می‌شود."
        />
        <CardBody>
          <form onSubmit={submit} className="grid items-start gap-3 md:grid-cols-[1fr_14rem_auto]">
            <Field
              label="شماره موبایل"
              ltr
              inputMode="tel"
              value={mobile}
              error={mobileErr}
              onChange={(e) => setMobile(e.target.value)}
            />
            <label className="flex flex-col gap-1.5 text-sm font-medium">
              نقش
              <select
                value={role}
                onChange={(e) => setRole(e.target.value)}
                className="border-border bg-surface h-11 rounded-md border px-3 font-normal"
              >
                {Object.entries(ROLE_LABELS).map(([k, v]) => (
                  <option key={k} value={k}>
                    {v}
                  </option>
                ))}
              </select>
            </label>
            <Button type="submit" className="md:mt-[1.6rem]" loading={add.isPending}>
              افزودن
            </Button>
          </form>
          {add.error ? (
            <div className="mt-3">
              <ErrorState message={errorMessage(add.error)} />
            </div>
          ) : null}
        </CardBody>
      </Card>
      <Card>
        <CardHeader title="کارکنان" />
        {update.error ? (
          <div className="px-5 pt-4">
            <ErrorState message={errorMessage(update.error)} />
          </div>
        ) : null}
        {list.isPending ? (
          <CardBody>
            <Skeleton className="h-32" />
          </CardBody>
        ) : list.error ? (
          <CardBody>
            <ErrorState message={errorMessage(list.error)} />
          </CardBody>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-surface-muted text-fg-muted">
                <tr>
                  <th className="px-5 py-3 text-start font-medium">نام</th>
                  <th className="px-5 py-3 text-start font-medium">موبایل</th>
                  <th className="px-5 py-3 text-start font-medium">نقش</th>
                  <th className="px-5 py-3 text-start font-medium">وضعیت</th>
                  <th className="px-5 py-3" />
                </tr>
              </thead>
              <tbody className="divide-border divide-y">
                {list.data.map((m) => (
                  <tr key={m.id}>
                    <td className="px-5 py-3">{m.full_name ?? "—"}</td>
                    <td className="ltr px-5 py-3 text-start">{m.mobile}</td>
                    <td className="px-5 py-3">
                      <select
                        aria-label={`نقش ${m.mobile}`}
                        value={m.role_code}
                        onChange={(e) =>
                          update.mutate({ id: m.id, body: { role_code: e.target.value } })
                        }
                        className="border-border bg-surface h-9 rounded-md border px-2"
                      >
                        {Object.entries(ROLE_LABELS).map(([k, v]) => (
                          <option key={k} value={k}>
                            {v}
                          </option>
                        ))}
                      </select>
                    </td>
                    <td className="px-5 py-3">
                      <Badge tone={STATUS[m.status]?.tone}>{STATUS[m.status]?.label}</Badge>
                    </td>
                    <td className="px-5 py-3 text-end">
                      {m.status === "active" ? (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => update.mutate({ id: m.id, body: { status: "suspended" } })}
                        >
                          تعلیق
                        </Button>
                      ) : (
                        <Button
                          size="sm"
                          variant="ghost"
                          onClick={() => update.mutate({ id: m.id, body: { status: "active" } })}
                        >
                          فعال‌سازی
                        </Button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
