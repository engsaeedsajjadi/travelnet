"use client";

import { formatJalaliDateTime, formatMoney } from "@travelnet/shared";
import { Badge, Button, ErrorState, Field, OFFER_STATUS, Select } from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { REVISION_LABELS, VALIDITY_OPTIONS, hoursFromNow, tomanToRials } from "@/lib/marketplace";
import type { AcceptOut, Offer } from "@/lib/types";

type Side = "agency" | "supplier";
type Mode = "counter" | "agree" | null;

const ACTIVE = new Set(["pending_agency", "pending_supplier"]);

/** One offer with its negotiation history and the actions available to `side`. */
export function OfferCard({
  offer,
  side,
  invalidate,
  onAccepted,
}: {
  offer: Offer;
  side: Side;
  invalidate: QueryKey[];
  onAccepted?: (r: AcceptOut) => void;
}) {
  const qc = useQueryClient();
  const myTurn = offer.status === (side === "agency" ? "pending_agency" : "pending_supplier");
  const base = side === "agency" ? "/marketplace/offers" : "/suppliers/current/offers";
  const scope = side === "agency" ? { agency: true } : { supplier: true };
  const [mode, setMode] = useState<Mode>(null);
  const [amount, setAmount] = useState("");
  const [validity, setValidity] = useState("24");
  const [message, setMessage] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const act = useMutation({
    mutationFn: ({ action, body }: { action: string; body: Record<string, unknown> }) =>
      api<unknown>(`${base}/${offer.id}/${action}`, { method: "POST", body, ...scope }),
    onSuccess: (res, vars) => {
      setMode(null);
      setAmount("");
      setMessage("");
      for (const key of invalidate) void qc.invalidateQueries({ queryKey: key });
      if (vars.action === "accept" && onAccepted) onAccepted(res as AcceptOut);
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);
    try {
      const body: Record<string, unknown> = {
        round: offer.rounds,
        valid_until: hoursFromNow(validity),
        message: message || null,
      };
      if (mode === "counter") body.amount = tomanToRials(amount);
      act.mutate({ action: mode!, body });
    } catch {
      setFormError("مبلغ را به تومان و به‌صورت عدد صحیح وارد کنید.");
    }
  };

  const status = OFFER_STATUS[offer.status];
  const money = (n: number) => formatMoney({ amount: n, currency: offer.currency });

  return (
    <article className="border-border rounded-lg border p-4" data-testid="offer-card">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="font-medium">
            {side === "agency" ? offer.supplier.name_fa : `پیشنهاد برای ${offer.rfq_reference}`}
          </p>
          <p className="text-fg-muted text-xs">
            اعتبار تا {formatJalaliDateTime(offer.valid_until)} · دور{" "}
            {offer.rounds.toLocaleString("fa-IR")}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span className="text-lg font-semibold">{money(offer.current_amount)}</span>
          <Badge tone={status?.tone ?? "neutral"}>{status?.label ?? offer.status}</Badge>
        </div>
      </header>

      <ol className="border-border mt-3 flex flex-col gap-2 border-s ps-4 text-sm">
        {offer.revisions.map((r) => (
          <li key={r.round}>
            <span className="font-medium">
              {r.author_side === "agency" ? "آژانس" : "تأمین‌کننده"} · {REVISION_LABELS[r.action]}
            </span>{" "}
            <span>{money(r.amount)}</span>
            <span className="text-fg-muted"> · {formatJalaliDateTime(r.created_at)}</span>
            {r.message ? <p className="text-fg-muted">«{r.message}»</p> : null}
          </li>
        ))}
      </ol>
      {offer.closed_reason ? (
        <p className="text-fg-muted mt-2 text-xs">توضیح: {offer.closed_reason}</p>
      ) : null}

      {act.error ? (
        <div className="mt-3">
          <ErrorState message={errorMessage(act.error)} />
        </div>
      ) : null}

      {ACTIVE.has(offer.status) ? (
        <div className="mt-3 flex flex-wrap gap-2">
          {myTurn && side === "agency" ? (
            <Button
              size="sm"
              disabled={act.isPending}
              onClick={() => act.mutate({ action: "accept", body: { round: offer.rounds } })}
            >
              پذیرش و واگذاری
            </Button>
          ) : null}
          {myTurn && side === "supplier" ? (
            <Button size="sm" variant="secondary" onClick={() => setMode("agree")}>
              موافقت با مبلغ آژانس
            </Button>
          ) : null}
          {myTurn ? (
            <Button size="sm" variant="secondary" onClick={() => setMode("counter")}>
              پیشنهاد متقابل
            </Button>
          ) : null}
          <Button
            size="sm"
            variant="ghost"
            disabled={act.isPending}
            onClick={() =>
              act.mutate({
                action: side === "agency" ? "reject" : "withdraw",
                body: { round: offer.rounds },
              })
            }
          >
            {side === "agency" ? "رد پیشنهاد" : "پس گرفتن پیشنهاد"}
          </Button>
        </div>
      ) : null}

      {mode ? (
        <form
          onSubmit={submit}
          className="bg-surface-muted mt-3 grid gap-3 rounded-md p-3 sm:grid-cols-2"
        >
          {mode === "counter" ? (
            <Field
              label="مبلغ کل (تومان)"
              inputMode="numeric"
              required
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              error={formError ?? undefined}
            />
          ) : (
            <p className="text-sm sm:col-span-1">
              موافقت با {money(offer.current_amount)}. پس از موافقت، آژانس باید پیشنهاد را بپذیرد.
            </p>
          )}
          <Select
            label="اعتبار پیشنهاد"
            value={validity}
            onChange={(e) => setValidity(e.target.value)}
            options={VALIDITY_OPTIONS}
          />
          <Field
            label="پیام (اختیاری)"
            maxLength={1000}
            value={message}
            onChange={(e) => setMessage(e.target.value)}
          />
          <div className="flex items-end gap-2">
            <Button type="submit" size="sm" disabled={act.isPending}>
              ارسال
            </Button>
            <Button type="button" size="sm" variant="ghost" onClick={() => setMode(null)}>
              انصراف
            </Button>
          </div>
        </form>
      ) : null}
    </article>
  );
}
