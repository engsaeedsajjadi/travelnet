"use client";

import { Button, Card, CardBody, CardHeader, ErrorState, Field, Skeleton } from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { PartnershipsList } from "@/components/partnerships-list";
import { percentToBps } from "@/lib/marketplace";
import type { AgencyDirectoryEntry, Page } from "@/lib/types";

export default function SupplierPartnershipsPage() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [pct, setPct] = useState("0");
  const [pctError, setPctError] = useState<string | null>(null);
  const agencies = useQuery({
    queryKey: ["supplier", "agency-directory", q],
    queryFn: () =>
      api<Page<AgencyDirectoryEntry>>(
        `/suppliers/current/agency-directory?page_size=20${q.trim() ? `&q=${encodeURIComponent(q.trim())}` : ""}`,
        { supplier: true },
      ),
  });
  const invite = useMutation({
    mutationFn: (agency_id: string) =>
      api("/suppliers/current/partnerships", {
        method: "POST",
        body: { agency_id, commission_bps: percentToBps(pct) },
        supplier: true,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["supplier", "partnerships"] });
      void qc.invalidateQueries({ queryKey: ["supplier", "agency-directory"] });
    },
  });
  const send = (id: string) => {
    try {
      percentToBps(pct);
      setPctError(null);
      invite.mutate(id);
    } catch {
      setPctError("درصد کمیسیون را بین ۰ تا ۵۰ وارد کنید.");
    }
  };

  return (
    <div className="grid gap-6 xl:grid-cols-[1fr_24rem]">
      <PartnershipsList side="supplier" />
      <Card>
        <CardHeader
          title="دعوت آژانس به همکاری"
          description="فقط آژانس‌های احرازشده نمایش داده می‌شوند."
        />
        <CardBody>
          <div className="flex flex-col gap-3">
            <Field label="جستجوی آژانس" value={q} onChange={(e) => setQ(e.target.value)} />
            <Field
              label="کمیسیون پیشنهادی (درصد)"
              inputMode="decimal"
              value={pct}
              onChange={(e) => setPct(e.target.value)}
              error={pctError ?? undefined}
            />
            {invite.error ? <ErrorState message={errorMessage(invite.error)} /> : null}
            {agencies.isPending ? (
              <Skeleton className="h-20" />
            ) : agencies.error ? (
              <ErrorState message={errorMessage(agencies.error)} />
            ) : (
              <ul className="divide-border divide-y text-sm">
                {agencies.data.items.map((a) => (
                  <li key={a.id} className="flex items-center justify-between gap-2 py-2">
                    <span>
                      {a.name_fa}
                      {a.city ? <span className="text-fg-muted"> · {a.city}</span> : null}
                    </span>
                    {a.partnership_status &&
                    ["pending", "active"].includes(a.partnership_status) ? (
                      <span className="text-fg-muted text-xs">درخواست ثبت شده</span>
                    ) : (
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={invite.isPending}
                        onClick={() => send(a.id)}
                      >
                        دعوت
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        </CardBody>
      </Card>
    </div>
  );
}
