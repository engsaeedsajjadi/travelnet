"use client";

import { formatJalaliDate, formatJalaliDateTime, formatMoney } from "@travelnet/shared";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  RFQ_STATUS,
  SERVICE_LABELS,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "next/navigation";
import { useState } from "react";
import { OfferCard } from "@/components/offer-card";
import { AUDIENCE_LABELS, paxSummary } from "@/lib/marketplace";
import Link from "next/link";
import type { AcceptOut, Page, PriceLock, RfqDetail } from "@/lib/types";

export default function AgencyRfqPage() {
  const { id } = useParams<{ id: string }>();
  const qc = useQueryClient();
  const key = ["marketplace", "rfq", id];
  const rfq = useQuery({
    queryKey: key,
    queryFn: () => api<RfqDetail>(`/marketplace/rfqs/${id}`, { agency: true }),
    refetchInterval: 30_000,
  });
  const [accepted, setAccepted] = useState<AcceptOut | null>(null);
  const locks = useQuery({
    queryKey: ["marketplace", "price-locks", "active"],
    queryFn: () =>
      api<Page<PriceLock>>("/marketplace/price-locks?status=active&page_size=100", {
        agency: true,
      }),
  });
  const activeLock = locks.data?.items.find((l) => l.rfq_id === id);
  const cancel = useMutation({
    mutationFn: () =>
      api<RfqDetail>(`/marketplace/rfqs/${id}/cancel`, { method: "POST", body: {}, agency: true }),
    onSuccess: (r) => qc.setQueryData(key, r),
  });

  if (rfq.isPending) return <Skeleton className="h-40" />;
  if (rfq.error)
    return <ErrorState message={errorMessage(rfq.error)} onRetry={() => rfq.refetch()} />;
  const r = rfq.data;
  const st = RFQ_STATUS[r.status];

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader
          title={r.title}
          description={
            <span>
              <span className="ltr inline-block">{r.reference}</span> ·{" "}
              {SERVICE_LABELS[r.service_type]} · {AUDIENCE_LABELS[r.audience]}
            </span>
          }
          action={
            <div className="flex items-center gap-2">
              <Badge tone={st?.tone ?? "neutral"}>{st?.label ?? r.status}</Badge>
              {r.status === "open" ? (
                <Button
                  size="sm"
                  variant="ghost"
                  disabled={cancel.isPending}
                  onClick={() => cancel.mutate()}
                >
                  لغو استعلام
                </Button>
              ) : null}
            </div>
          }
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
                <dt className="text-fg-muted">بودجه</dt>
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
          {cancel.error ? <ErrorState message={errorMessage(cancel.error)} /> : null}
        </CardBody>
      </Card>

      {accepted ? (
        <div
          role="status"
          className="border-success/40 bg-success/10 rounded-md border p-4 text-sm"
        >
          پیشنهاد پذیرفته شد و قیمت{" "}
          <strong>
            {formatMoney({
              amount: accepted.price_lock.amount,
              currency: accepted.price_lock.currency,
            })}
          </strong>{" "}
          تا {formatJalaliDateTime(accepted.price_lock.expires_at)} برای شما قفل شد. این هنوز رزرو
          قطعی نیست؛ رزرو و تأیید تأمین‌کننده در مرحله رزرو انجام می‌شود.
        </div>
      ) : null}

      {activeLock ? (
        <div className="border-border bg-surface flex flex-wrap items-center justify-between gap-3 rounded-md border p-4 text-sm">
          <span>
            قیمت{" "}
            <strong>
              {formatMoney({ amount: activeLock.amount, currency: activeLock.currency })}
            </strong>{" "}
            تا {formatJalaliDateTime(activeLock.expires_at)} برای شما قفل است.
          </span>
          <Link
            href={`/bookings/new?lock=${activeLock.id}`}
            className="bg-primary text-primary-fg rounded-md px-4 py-2 font-medium"
          >
            ثبت رزرو با این قیمت
          </Link>
        </div>
      ) : null}

      <Card>
        <CardHeader title="پیشنهادها" />
        <CardBody>
          {r.offers.length === 0 ? (
            <EmptyState
              title="هنوز پیشنهادی نرسیده است"
              description="با رسیدن پیشنهاد، اعلان دریافت می‌کنید."
            />
          ) : (
            <div className="flex flex-col gap-4">
              {r.offers.map((o) => (
                <OfferCard
                  key={o.id}
                  offer={o}
                  side="agency"
                  invalidate={[key, ["marketplace", "rfqs"], ["marketplace", "price-locks"]]}
                  onAccepted={setAccepted}
                />
              ))}
            </div>
          )}
        </CardBody>
      </Card>
    </div>
  );
}
