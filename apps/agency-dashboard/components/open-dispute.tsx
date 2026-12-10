"use client";

import { formatMoney, parseIrrInput } from "@travelnet/shared";
import { Button, ErrorState, Field, Select } from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import { textarea } from "@/components/tickets-view";
import { DISPUTE_REASONS } from "@/lib/phase7";
import type { Booking, DisputeDetail } from "@/lib/types";

/** Buyer-side form to dispute a paid booking. The platform decides; nothing is refunded here. */
export function OpenDispute({ booking }: { booking: Booking }) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const refundable = booking.paid_amount - booking.refunded_amount;
  const create = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api<DisputeDetail>(`/agencies/current/bookings/${booking.id}/disputes`, {
        method: "POST",
        body,
        agency: true,
      }),
    onSuccess: () => router.push("/disputes"),
  });
  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    let rial: bigint;
    try {
      rial = parseIrrInput(String(f.get("amount") ?? "").trim(), "IRT");
    } catch {
      setFormError("مبلغ را به عدد صحیح (تومان) وارد کنید.");
      return;
    }
    if (rial <= 0n || rial > BigInt(refundable)) {
      setFormError("مبلغ باید بیشتر از صفر و حداکثر برابر مبلغ قابل اعتراض باشد.");
      return;
    }
    setFormError(null);
    create.mutate({
      reason: f.get("reason"),
      description: f.get("description"),
      claimed_amount: Number(rial),
    });
  };
  if (!open)
    return (
      <div>
        <Button variant="outline" onClick={() => setOpen(true)}>
          ثبت اعتراض…
        </Button>
      </div>
    );
  return (
    <form onSubmit={submit} className="border-border flex flex-col gap-3 rounded-md border p-4">
      <p className="text-fg-muted text-sm">
        حداکثر مبلغ قابل اعتراض: {formatMoney({ amount: refundable, currency: booking.currency })}.
        تأمین‌کننده امکان پاسخ دارد و رأی نهایی با تراول‌نت است.
      </p>
      <Select label="علت" name="reason" options={DISPUTE_REASONS} defaultValue="quality" />
      {textarea("description", "شرح اعتراض (حداقل ۱۰ حرف)")}
      <Field
        label="مبلغ درخواستی (تومان)"
        name="amount"
        inputMode="numeric"
        ltr
        error={formError ?? undefined}
      />
      <div className="flex gap-2">
        <Button type="submit" loading={create.isPending}>
          ثبت اعتراض
        </Button>
        <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
          انصراف
        </Button>
      </div>
      {create.error ? <ErrorState message={errorMessage(create.error)} /> : null}
    </form>
  );
}
