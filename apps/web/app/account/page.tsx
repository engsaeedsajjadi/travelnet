"use client";

import { formatJalaliDateTime } from "@travelnet/shared";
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
import { api, authCall, errorMessage } from "@travelnet/ui/app";
import { isApiError } from "@travelnet/contracts";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Monitor } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { SiteFooter, SiteHeader } from "@/components/site-header";

interface Me {
  id: string;
  mobile: string;
  full_name: string | null;
  email: string | null;
  created_at: string;
}
interface SessionRow {
  id: string;
  auth_method: string;
  user_agent: string | null;
  ip_address: string | null;
  created_at: string;
  last_used_at: string | null;
  revoked_at: string | null;
  is_current: boolean;
}

export default function AccountPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const me = useQuery({ queryKey: ["me"], queryFn: () => api<Me>("/users/me") });
  const sessions = useQuery({
    queryKey: ["sessions"],
    queryFn: () => api<SessionRow[]>("/auth/sessions"),
    enabled: me.isSuccess,
  });
  const revoke = useMutation({
    mutationFn: (id: string) => api(`/auth/sessions/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["sessions"] }),
  });

  useEffect(() => {
    if (isApiError(me.error) && me.error.status === 401) router.replace("/login");
  }, [me.error, router]);

  return (
    <>
      <SiteHeader />
      <main className="mx-auto grid max-w-4xl gap-6 px-4 py-10">
        <Card>
          <CardHeader
            title="حساب کاربری"
            action={
              <Button
                variant="ghost"
                size="sm"
                onClick={async () => {
                  await authCall("logout");
                  router.replace("/login");
                }}
              >
                خروج
              </Button>
            }
          />
          <CardBody>
            {me.isPending ? (
              <Skeleton className="h-24" />
            ) : me.error ? (
              <ErrorState message={errorMessage(me.error)} onRetry={() => me.refetch()} />
            ) : (
              <ProfileForm key={me.data.id} me={me.data} />
            )}
          </CardBody>
        </Card>
        <Card>
          <CardHeader
            title="نشست‌های فعال"
            description="دستگاه‌هایی که با حساب شما وارد شده‌اند."
          />
          <CardBody className="divide-border flex flex-col divide-y p-0">
            {sessions.data
              ?.filter((s) => !s.revoked_at)
              .map((s) => (
                <div key={s.id} className="flex items-center gap-4 px-5 py-3 text-sm">
                  <Monitor className="text-fg-muted size-4" aria-hidden />
                  <div className="min-w-0 flex-1">
                    <p className="ltr truncate">{s.user_agent ?? "—"}</p>
                    <p className="text-fg-muted text-xs">
                      {s.last_used_at ? formatJalaliDateTime(s.last_used_at) : ""} ·{" "}
                      <span className="ltr">{s.ip_address ?? ""}</span>
                    </p>
                  </div>
                  {s.is_current ? (
                    <Badge tone="info">این دستگاه</Badge>
                  ) : (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => revoke.mutate(s.id)}
                      loading={revoke.isPending && revoke.variables === s.id}
                    >
                      خروج از این دستگاه
                    </Button>
                  )}
                </div>
              ))}
          </CardBody>
        </Card>
      </main>
      <SiteFooter />
    </>
  );
}

function ProfileForm({ me }: { me: Me }) {
  const qc = useQueryClient();
  const [name, setName] = useState(me.full_name ?? "");
  const save = useMutation({
    mutationFn: () => api<Me>("/users/me", { method: "PATCH", body: { full_name: name } }),
    onSuccess: (d) => qc.setQueryData(["me"], d),
  });
  return (
    <form
      className="grid gap-4 md:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <Field label="شماره موبایل" value={me.mobile} readOnly ltr />
      <Field label="نام و نام خانوادگی" value={name} onChange={(e) => setName(e.target.value)} />
      <div className="flex items-center gap-3 md:col-span-2">
        <Button type="submit" loading={save.isPending} disabled={name.trim().length < 2}>
          ذخیره
        </Button>
        {save.isSuccess ? <Badge tone="success">ذخیره شد</Badge> : null}
        {save.error ? (
          <span className="text-danger text-sm">{errorMessage(save.error)}</span>
        ) : null}
      </div>
    </form>
  );
}
