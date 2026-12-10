"use client";

import { formatJalaliDate, formatJalaliDateTime, formatMoney } from "@travelnet/shared";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  ErrorState,
  Field,
  RFQ_STATUS,
  SERVICE_LABELS,
  Select,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { OfferCard } from "@/components/offer-card";
import { VALIDITY_OPTIONS, hoursFromNow, paxSummary, tomanToRials } from "@/lib/marketplace";
import type { Offer, Page, Product, SupplierRfq } from "@/lib/types";

const LIVE = new Set(["pending_agency", "pending_supplier"]);

export default function SupplierRfqPage() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  const key = ["supplier", "rfq", id];
  const rfq = useQuery({
    queryKey: key,
    queryFn: () => api<SupplierRfq>(`/suppliers/current/rfqs/${id}`, { supplier: true }),
    refetchInterval: 30_000,
  });
  const products = useQuery({
    queryKey: ["supplier", "products", "published"],
    queryFn: () =>
      api<Page<Product>>("/suppliers/current/products?status=published&page_size=100", {
        supplier: true,
      }),
  });
  const [amount, setAmount] = useState("");
  const [validity, setValidity] = useState("48");
  const [productId, setProductId] = useState("");
  const [message, setMessage] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const submitOffer = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api<Offer>(`/suppliers/current/rfqs/${id}/offers`, { method: "POST", body, supplier: true }),
    onSuccess: () => {
      setAmount("");
      setMessage("");
      void qc.invalidateQueries({ queryKey: key });
      void qc.invalidateQueries({ queryKey: ["supplier", "rfqs"] });
    },
  });

  if (rfq.isPending) return <Skeleton className="h-40" />;
  if (rfq.error)
    return <ErrorState message={errorMessage(rfq.error)} onRetry={() => rfq.refetch()} />;
  const r = rfq.data;
  const st = RFQ_STATUS[r.status];
  const canOffer = r.accepting_offers && !(r.my_offer && LIVE.has(r.my_offer.status));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setFormError(null);
    let rials: number;
    try {
      rials = tomanToRials(amount);
    } catch {
      return setFormError("مبلغ را به تومان و به‌صورت عدد صحیح وارد کنید.");
    }
    submitOffer.mutate({
      amount: rials,
      valid_until: hoursFromNow(validity),
      product_id: productId || null,
      message: message || null,
    });
  };

  return (
    <div className="grid gap-6 xl:grid-cols-[1fr_24rem]">
      <div className="flex flex-col gap-6">
        <Card>
          <CardHeader
            title={r.title}
            description={`${r.agency.name_fa} · ${SERVICE_LABELS[r.service_type]}`}
            action={<Badge tone={st?.tone ?? "neutral"}>{st?.label ?? r.status}</Badge>}
          />
          <CardBody>
            <dl className="grid gap-3 text-sm sm:grid-cols-3">
              <div>
                <dt className="text-fg-muted">تاریخ</dt>
                <dd>
                  {formatJalaliDate(r.start_date)}
                  {r.end_date ? ` تا ${formatJalaliDate(r.end_date)}` : ""}
                </dd>
              </div>
              <div>
                <dt className="text-fg-muted">مسافران</dt>
                <dd>{paxSummary(r)}</dd>
              </div>
              <div>
                <dt className="text-fg-muted">مهلت پیشنهاد</dt>
                <dd>{formatJalaliDateTime(r.expires_at)}</dd>
              </div>
              {r.budget_amount ? (
                <div>
                  <dt className="text-fg-muted">بودجه آژانس</dt>
                  <dd>{formatMoney({ amount: r.budget_amount, currency: r.currency })}</dd>
                </div>
              ) : null}
              {r.details ? (
                <div className="sm:col-span-3">
                  <dt className="text-fg-muted">توضیحات</dt>
                  <dd className="whitespace-pre-line">{r.details}</dd>
                </div>
              ) : null}
            </dl>
          </CardBody>
        </Card>
        {r.my_offer ? (
          <OfferCard offer={r.my_offer} side="supplier" invalidate={[key, ["supplier", "rfqs"]]} />
        ) : null}
      </div>

      <Card>
        <CardHeader title="ثبت پیشنهاد" />
        <CardBody>
          {!canOffer ? (
            <p className="text-fg-muted text-sm">
              {r.accepting_offers
                ? "پیشنهاد فعال شما در حال بررسی است."
                : "این استعلام دیگر پیشنهاد نمی‌پذیرد."}
            </p>
          ) : (
            <form onSubmit={submit} className="flex flex-col gap-3">
              {formError || submitOffer.error ? (
                <ErrorState message={formError ?? errorMessage(submitOffer.error)} />
              ) : null}
              <Field
                label="مبلغ کل (تومان)"
                inputMode="numeric"
                required
                value={amount}
                onChange={(e) => setAmount(e.target.value)}
              />
              <Select
                label="اعتبار پیشنهاد"
                value={validity}
                onChange={(e) => setValidity(e.target.value)}
                options={VALIDITY_OPTIONS}
              />
              <Select
                label="محصول مرتبط (اختیاری)"
                value={productId}
                onChange={(e) => setProductId(e.target.value)}
                options={[
                  { value: "", label: "—" },
                  ...(products.data?.items ?? [])
                    .filter((p) => p.service_type === r.service_type)
                    .map((p) => ({ value: p.id, label: p.title_fa })),
                ]}
              />
              <Field
                label="توضیحات (اختیاری)"
                maxLength={1000}
                value={message}
                onChange={(e) => setMessage(e.target.value)}
              />
              <Button type="submit" disabled={submitOffer.isPending}>
                ارسال پیشنهاد
              </Button>
            </form>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
