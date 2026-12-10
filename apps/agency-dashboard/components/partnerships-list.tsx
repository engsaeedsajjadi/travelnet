"use client";

import { formatJalaliDate } from "@travelnet/shared";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  EmptyState,
  ErrorState,
  Field,
  PARTNERSHIP_STATUS,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { bpsToPercent, percentToBps } from "@/lib/marketplace";
import type { Page, Partnership } from "@/lib/types";

type Side = "agency" | "supplier";

function actionsFor(p: Partnership, side: Side): Array<{ action: string; label: string }> {
  const incoming = p.initiated_by !== side;
  if (p.status === "pending" && incoming)
    return [
      { action: "accept", label: "پذیرش" },
      { action: "reject", label: "رد" },
    ];
  if (p.status === "pending") return [{ action: "cancel", label: "لغو درخواست" }];
  if (p.status === "active") return [{ action: "terminate", label: "خاتمه همکاری" }];
  return [];
}

export function PartnershipsList({ side }: { side: Side }) {
  const qc = useQueryClient();
  const base = side === "agency" ? "/marketplace/partnerships" : "/suppliers/current/partnerships";
  const scope = side === "agency" ? { agency: true } : { supplier: true };
  const key = [side, "partnerships"];
  const list = useQuery({
    queryKey: key,
    queryFn: () => api<Page<Partnership>>(`${base}?page_size=100`, scope),
  });
  const [commission, setCommission] = useState<Record<string, string>>({});
  const [inputError, setInputError] = useState<string | null>(null);

  const act = useMutation({
    mutationFn: ({ id, action, body }: { id: string; action: string; body: object }) =>
      api<Partnership>(`${base}/${id}/${action}`, { method: "POST", body, ...scope }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });
  const terms = useMutation({
    mutationFn: ({ p, bps }: { p: Partnership; bps: number }) =>
      api<Partnership>(`${base}/${p.id}`, {
        method: "PATCH",
        body: { commission_bps: bps, version: p.version },
        ...scope,
      }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });

  const bpsFor = (id: string): number | undefined => {
    const text = commission[id];
    if (!text) return undefined;
    try {
      setInputError(null);
      return percentToBps(text);
    } catch {
      setInputError("درصد کمیسیون را بین ۰ تا ۵۰ و حداکثر با دو رقم اعشار وارد کنید.");
      throw new Error("invalid");
    }
  };

  const run = (p: Partnership, action: string) => {
    try {
      const bps = side === "supplier" && action === "accept" ? bpsFor(p.id) : undefined;
      act.mutate({
        id: p.id,
        action,
        body: bps === undefined ? {} : { commission_bps: bps },
      });
    } catch {
      /* message shown */
    }
  };

  const err = act.error ?? terms.error;
  return (
    <Card>
      <CardHeader
        title="همکاری‌ها"
        description={
          side === "agency"
            ? "کمیسیون را تأمین‌کننده تعیین می‌کند و پس از تغییر به شما اطلاع داده می‌شود."
            : "کمیسیون، سهم آژانس از فروش محصولات شماست. این عدد شرط توافقی است، نه پرداخت."
        }
      />
      {err || inputError ? (
        <div className="p-5">
          <ErrorState message={inputError ?? errorMessage(err)} />
        </div>
      ) : null}
      {list.isPending ? (
        <Skeleton className="m-5 h-24" />
      ) : list.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />
        </div>
      ) : list.data.items.length === 0 ? (
        <EmptyState
          title="هنوز همکاری‌ای ندارید"
          description={
            side === "agency"
              ? "از فهرست تأمین‌کنندگان، درخواست همکاری بفرستید."
              : "از فرم دعوت، آژانس‌های احرازشده را به همکاری دعوت کنید."
          }
        />
      ) : (
        <ul className="divide-border divide-y">
          {list.data.items.map((p) => {
            const st = PARTNERSHIP_STATUS[p.status];
            const other = side === "agency" ? p.supplier : p.agency;
            const editable =
              side === "supplier" &&
              (p.status === "active" || (p.status === "pending" && p.initiated_by !== "agency"));
            const acceptsCommission =
              side === "supplier" && p.status === "pending" && p.initiated_by === "agency";
            return (
              <li key={p.id} className="flex flex-col gap-3 px-5 py-4" data-testid="partnership">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-medium">{other.name_fa}</p>
                    <p className="text-fg-muted text-sm">
                      کمیسیون آژانس: {bpsToPercent(p.commission_bps)} ·{" "}
                      {p.initiated_by === side ? "درخواست شما" : "درخواست طرف مقابل"} ·{" "}
                      {formatJalaliDate(p.created_at)}
                    </p>
                    {p.message ? <p className="text-fg-muted text-sm">«{p.message}»</p> : null}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={st?.tone ?? "neutral"}>{st?.label ?? p.status}</Badge>
                    {actionsFor(p, side).map((a) => (
                      <Button
                        key={a.action}
                        size="sm"
                        variant={a.action === "accept" ? "primary" : "ghost"}
                        disabled={act.isPending}
                        onClick={() => run(p, a.action)}
                      >
                        {a.label}
                      </Button>
                    ))}
                  </div>
                </div>
                {editable || acceptsCommission ? (
                  <div className="flex flex-wrap items-end gap-2">
                    <div className="w-40">
                      <Field
                        label="کمیسیون (درصد)"
                        inputMode="decimal"
                        value={commission[p.id] ?? ""}
                        placeholder={(p.commission_bps / 100).toString()}
                        onChange={(e) => setCommission((c) => ({ ...c, [p.id]: e.target.value }))}
                      />
                    </div>
                    {editable ? (
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={terms.isPending || !commission[p.id]}
                        onClick={() => {
                          try {
                            const bps = bpsFor(p.id);
                            if (bps !== undefined) terms.mutate({ p, bps });
                          } catch {
                            /* message shown */
                          }
                        }}
                      >
                        ثبت کمیسیون
                      </Button>
                    ) : null}
                  </div>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </Card>
  );
}
