"use client";

import { formatJalaliDate, formatJalaliDateTime, formatMoney } from "@travelnet/shared";
import {
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  LEDGER_KIND,
  SandboxNotice,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { signedMoney } from "@/lib/finance";
import type { Page, Payout, StatementLine, SupplierPosition } from "@/lib/types";

export default function SupplierFinancePage() {
  const pos = useQuery({
    queryKey: ["supplier", "finance"],
    queryFn: () => api<SupplierPosition>("/suppliers/current/finance", { supplier: true }),
  });
  const lines = useQuery({
    queryKey: ["supplier", "finance", "lines"],
    queryFn: () =>
      api<Page<StatementLine>>("/suppliers/current/finance/transactions?page_size=50", {
        supplier: true,
      }),
  });
  const payouts = useQuery({
    queryKey: ["supplier", "payouts"],
    queryFn: () => api<Page<Payout>>("/suppliers/current/payouts?page_size=50", { supplier: true }),
  });
  const p = pos.data;

  return (
    <div className="flex flex-col gap-6">
      <Card>
        <CardHeader
          title="طلب از تراول‌نت"
          description="سهم شما از رزروهای قطعی و پرداخت‌شده، پس از کسر کمیسیون. هر رزرو پس از پایان خدمت و گذشت روزهای تسویه قرارداد، قابل تسویه می‌شود."
        />
        <CardBody>
          {pos.isPending ? (
            <Skeleton className="h-20" />
          ) : pos.error ? (
            <ErrorState message={errorMessage(pos.error)} onRetry={() => pos.refetch()} />
          ) : p ? (
            <div className="flex flex-col gap-4">
              <dl className="grid gap-4 text-sm sm:grid-cols-4">
                <div>
                  <dt className="text-fg-muted">مانده طلب</dt>
                  <dd className="text-lg font-bold">
                    {formatMoney({ amount: p.balance, currency: p.currency })}
                  </dd>
                </div>
                <div>
                  <dt className="text-fg-muted">قابل تسویه</dt>
                  <dd className="font-medium">
                    {formatMoney({ amount: p.available, currency: p.currency })}
                  </dd>
                </div>
                <div>
                  <dt className="text-fg-muted">هنوز سررسید نشده</dt>
                  <dd>{formatMoney({ amount: p.not_yet_due, currency: p.currency })}</dd>
                </div>
                <div>
                  <dt className="text-fg-muted">مجموع واریزها</dt>
                  <dd>{formatMoney({ amount: p.paid_out, currency: p.currency })}</dd>
                </div>
              </dl>
              {p.is_sandbox ? (
                <SandboxNotice>
                  پرداخت‌ها از درگاه آزمایشی آمده‌اند و پول واقعی پشت آن‌ها نیست.
                </SandboxNotice>
              ) : null}
            </div>
          ) : null}
        </CardBody>
      </Card>

      <div className="grid gap-6 xl:grid-cols-2">
        <Card>
          <CardHeader title="گردش حساب" />
          {lines.isPending ? (
            <Skeleton className="m-5 h-32" />
          ) : lines.error ? (
            <div className="p-5">
              <ErrorState message={errorMessage(lines.error)} />
            </div>
          ) : lines.data.items.length === 0 ? (
            <EmptyState title="هنوز گردشی ثبت نشده است" />
          ) : (
            <ul className="divide-border divide-y text-sm">
              {lines.data.items.map((l) => (
                <li
                  key={l.id}
                  className="flex flex-wrap items-center justify-between gap-2 px-5 py-3"
                >
                  <span>
                    <span className="font-medium">{LEDGER_KIND[l.kind] ?? l.kind}</span>
                    <span className="text-fg-muted block text-xs">
                      {l.memo} · {formatJalaliDateTime(l.created_at)}
                      {l.booking_id ? (
                        <>
                          {" · "}
                          <Link
                            className="text-primary underline"
                            href={`/supplier/bookings/${l.booking_id}`}
                          >
                            رزرو
                          </Link>
                        </>
                      ) : null}
                    </span>
                  </span>
                  <span
                    className={`ltr inline-block font-medium ${l.amount < 0 ? "text-danger" : "text-success"}`}
                  >
                    {signedMoney(l.amount, l.currency)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card>
          <CardHeader
            title="واریزهای تسویه"
            description="انتقال‌های بانکی که تراول‌نت به حساب شما انجام داده و با شماره پیگیری بانک ثبت کرده است."
          />
          {payouts.isPending ? (
            <Skeleton className="m-5 h-24" />
          ) : payouts.error ? (
            <div className="p-5">
              <ErrorState message={errorMessage(payouts.error)} />
            </div>
          ) : payouts.data.items.length === 0 ? (
            <EmptyState title="هنوز واریزی ثبت نشده است" />
          ) : (
            <ul className="divide-border divide-y text-sm">
              {payouts.data.items.map((x) => (
                <li
                  key={x.id}
                  className="flex flex-wrap items-center justify-between gap-2 px-5 py-3"
                >
                  <span>
                    {formatJalaliDate(x.paid_on)} · پیگیری:{" "}
                    <span className="ltr inline-block">{x.bank_reference}</span>
                    {x.note ? <span className="text-fg-muted block text-xs">{x.note}</span> : null}
                  </span>
                  <span className="font-medium">
                    {formatMoney({ amount: x.amount, currency: x.currency })}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
