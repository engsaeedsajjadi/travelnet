"use client";

import { formatJalaliDateTime, formatMoney, parseIrrInput } from "@travelnet/shared";
import {
  Badge,
  Button,
  Card,
  CardBody,
  CardHeader,
  EmptyState,
  ErrorState,
  Field,
  JalaliDatePicker,
  LEDGER_KIND,
  REFUND_STATUS,
  SandboxNotice,
  Select,
  Skeleton,
} from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import type {
  Agency,
  FinanceOverview,
  JournalEntry,
  Page,
  Refund,
  SupplierPositionRow,
  Wallet,
} from "@/lib/types";

const money = (amount: number, currency = "IRR") => formatMoney({ amount, currency });

/** Toman typed by staff -> integer rials, or null when invalid. */
function tomanToRial(text: string): number | null {
  try {
    const r = parseIrrInput(text.trim(), "IRT");
    return r > 0n && r <= BigInt(Number.MAX_SAFE_INTEGER) ? Number(r) : null;
  } catch {
    return null;
  }
}

const today = () => new Date().toISOString().slice(0, 10);

function useInvalidateFinance() {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries({ queryKey: ["admin", "finance"] });
}

function OverviewCard() {
  const ov = useQuery({
    queryKey: ["admin", "finance", "overview"],
    queryFn: () => api<FinanceOverview>("/admin/finance/overview"),
  });
  return (
    <Card>
      <CardHeader
        title="دفاتر مالی تراول‌نت"
        description="مانده‌ها از روی آرتیکل‌های دفتر کل محاسبه می‌شوند؛ هیچ مانده‌ای جداگانه ذخیره نمی‌شود."
      />
      <CardBody>
        {ov.isPending ? (
          <Skeleton className="h-32" />
        ) : ov.error ? (
          <ErrorState message={errorMessage(ov.error)} onRetry={() => ov.refetch()} />
        ) : (
          <div className="flex flex-col gap-4 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={ov.data.balanced ? "success" : "danger"}>
                {ov.data.balanced ? "تراز آزمایشی برقرار است" : "تراز آزمایشی برقرار نیست!"}
              </Badge>
              <span className="text-fg-muted">
                جمع بدهکار {money(ov.data.total_debit)} · جمع بستانکار {money(ov.data.total_credit)}
              </span>
            </div>
            <dl className="grid gap-4 sm:grid-cols-3">
              {ov.data.platform_accounts.map((a) => (
                <div key={a.code}>
                  <dt className="text-fg-muted">{a.name_fa}</dt>
                  <dd className="font-medium">{money(a.balance, a.currency)}</dd>
                </div>
              ))}
              <div>
                <dt className="text-fg-muted">جمع کیف پول آژانس‌ها</dt>
                <dd className="font-medium">{money(ov.data.agency_wallets_total)}</dd>
              </div>
              <div>
                <dt className="text-fg-muted">جمع بدهی به تأمین‌کنندگان</dt>
                <dd className="font-medium">{money(ov.data.supplier_payables_total)}</dd>
              </div>
              <div>
                <dt className="text-fg-muted">بازپرداخت‌های درگاه</dt>
                <dd>
                  {ov.data.refunds_pending.toLocaleString("fa-IR")} در صف ·{" "}
                  {ov.data.refunds_failed.toLocaleString("fa-IR")} ناموفق
                </dd>
              </div>
            </dl>
            {ov.data.is_sandbox ? (
              <SandboxNotice>
                درگاه پرداخت آزمایشی است؛ مبالغ این دفاتر پول واقعی نیستند.
              </SandboxNotice>
            ) : null}
          </div>
        )}
      </CardBody>
    </Card>
  );
}

function RefundsCard() {
  const invalidate = useInvalidateFinance();
  const [status, setStatus] = useState("pending");
  const list = useQuery({
    queryKey: ["admin", "finance", "refunds", status],
    queryFn: () =>
      api<Page<Refund>>(`/admin/finance/refunds?page_size=50${status ? `&status=${status}` : ""}`),
  });
  const run = useMutation({
    mutationFn: (id: string) =>
      api<Refund>(`/admin/finance/refunds/${id}/process`, { method: "POST" }),
    onSuccess: invalidate,
  });
  return (
    <Card>
      <CardHeader
        title="بازپرداخت‌ها"
        description="بازپرداخت مشتریان مستقیم از طریق درگاه اجرا می‌شود. بازپرداخت آژانس‌ها همیشه به کیف پول است."
      />
      <div className="border-border border-b p-5">
        <Select
          label="وضعیت"
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          options={[
            { value: "", label: "همه" },
            ...Object.entries(REFUND_STATUS).map(([value, s]) => ({ value, label: s.label })),
          ]}
        />
      </div>
      {list.isPending ? (
        <Skeleton className="m-5 h-24" />
      ) : list.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(list.error)} />
        </div>
      ) : list.data.items.length === 0 ? (
        <EmptyState title="بازپرداختی در این وضعیت نیست" />
      ) : (
        <ul className="divide-border divide-y text-sm">
          {list.data.items.map((r) => {
            const s = REFUND_STATUS[r.status];
            const canRun =
              r.method === "gateway" && (r.status === "pending" || r.status === "failed");
            return (
              <li
                key={r.id}
                className="flex flex-wrap items-center justify-between gap-2 px-5 py-3"
              >
                <span>
                  {money(r.amount, r.currency)} ·{" "}
                  {r.method === "wallet" ? "به کیف پول آژانس" : "از طریق درگاه"}
                  <span className="text-fg-muted block text-xs">
                    {formatJalaliDateTime(r.created_at)}
                    {r.attempts ? ` · ${r.attempts.toLocaleString("fa-IR")} تلاش` : ""}
                    {r.last_error ? ` · ${r.last_error}` : ""}
                  </span>
                </span>
                <span className="flex items-center gap-2">
                  <Badge tone={s?.tone ?? "neutral"}>{s?.label ?? r.status}</Badge>
                  {canRun ? (
                    <Button
                      size="sm"
                      loading={run.isPending && run.variables === r.id}
                      onClick={() => run.mutate(r.id)}
                    >
                      {r.status === "failed" ? "تلاش دوباره" : "اجرا"}
                    </Button>
                  ) : null}
                </span>
              </li>
            );
          })}
        </ul>
      )}
      {run.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(run.error)} />
        </div>
      ) : null}
    </Card>
  );
}

function SettlementCard() {
  const invalidate = useInvalidateFinance();
  const [amount, setAmount] = useState("");
  const [ref, setRef] = useState("");
  const [day, setDay] = useState<string | null>(today());
  const [err, setErr] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api<JournalEntry>("/admin/finance/psp-settlements", { method: "POST", body }),
    onSuccess: () => {
      setAmount("");
      setRef("");
      invalidate();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const rial = tomanToRial(amount);
    if (rial === null || !ref.trim() || !day) {
      setErr("مبلغ، شماره پیگیری بانک و تاریخ را کامل وارد کنید.");
      return;
    }
    setErr(null);
    save.mutate({ amount: rial, bank_reference: ref.trim(), settled_on: day });
  };
  return (
    <Card>
      <CardHeader
        title="ثبت تسویه درگاه"
        description="مبلغی را که شرکت پرداخت واقعاً به حساب بانکی تراول‌نت واریز کرده، طبق صورت‌حساب بانک ثبت کنید."
      />
      <CardBody>
        <form onSubmit={submit} className="grid gap-3 sm:grid-cols-3">
          <Field
            label="مبلغ (تومان)"
            ltr
            inputMode="numeric"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
          />
          <Field
            label="شماره پیگیری بانک"
            ltr
            value={ref}
            onChange={(e) => setRef(e.target.value)}
          />
          <JalaliDatePicker label="تاریخ واریز" value={day} onChange={setDay} />
          <div className="sm:col-span-3">
            <Button type="submit" loading={save.isPending}>
              ثبت تسویه
            </Button>
          </div>
          {err || save.error ? (
            <div className="sm:col-span-3">
              <ErrorState message={err ?? errorMessage(save.error)} />
            </div>
          ) : null}
        </form>
      </CardBody>
    </Card>
  );
}

function SuppliersCard() {
  const invalidate = useInvalidateFinance();
  const rows = useQuery({
    queryKey: ["admin", "finance", "suppliers"],
    queryFn: () => api<SupplierPositionRow[]>("/admin/finance/suppliers"),
  });
  const [target, setTarget] = useState<SupplierPositionRow | null>(null);
  const [amount, setAmount] = useState("");
  const [ref, setRef] = useState("");
  const [day, setDay] = useState<string | null>(today());
  const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api("/admin/finance/payouts", { method: "POST", body }),
    onSuccess: () => {
      setTarget(null);
      setAmount("");
      setRef("");
      setNote("");
      invalidate();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const rial = tomanToRial(amount);
    if (!target || rial === null || !ref.trim() || !day) {
      setErr("مبلغ، شماره پیگیری بانک و تاریخ را کامل وارد کنید.");
      return;
    }
    setErr(null);
    save.mutate({
      supplier_id: target.supplier_id,
      amount: rial,
      bank_reference: ref.trim(),
      paid_on: day,
      note: note.trim() || null,
    });
  };
  return (
    <Card>
      <CardHeader
        title="تسویه با تأمین‌کنندگان"
        description="تراول‌نت انتقال وجه انجام نمی‌دهد. پس از واریز واقعی از بانک، آن را با شماره پیگیری اینجا ثبت کنید."
      />
      {rows.isPending ? (
        <Skeleton className="m-5 h-24" />
      ) : rows.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(rows.error)} />
        </div>
      ) : rows.data.length === 0 ? (
        <EmptyState title="هنوز طلبی برای تأمین‌کنندگان ثبت نشده است" />
      ) : (
        <ul className="divide-border divide-y text-sm">
          {rows.data.map((r) => (
            <li
              key={r.supplier_id}
              className="flex flex-wrap items-center justify-between gap-2 px-5 py-3"
            >
              <span>
                <span className="font-medium">{r.name_fa}</span>
                <span className="text-fg-muted block text-xs">
                  مانده {money(r.balance, r.currency)} · سررسید نشده{" "}
                  {money(r.not_yet_due, r.currency)} · واریز شده {money(r.paid_out, r.currency)}
                </span>
              </span>
              <span className="flex items-center gap-2">
                <span className="font-medium">قابل تسویه: {money(r.available, r.currency)}</span>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={r.available <= 0}
                  onClick={() => setTarget(r)}
                >
                  ثبت واریز
                </Button>
              </span>
            </li>
          ))}
        </ul>
      )}
      {target ? (
        <form onSubmit={submit} className="border-border grid gap-3 border-t p-5 sm:grid-cols-2">
          <p className="text-sm sm:col-span-2">
            ثبت واریز به <strong>{target.name_fa}</strong> (حداکثر {money(target.available)})
          </p>
          <Field
            label="مبلغ (تومان)"
            ltr
            inputMode="numeric"
            value={amount}
            onChange={(e) => setAmount(e.target.value)}
          />
          <Field
            label="شماره پیگیری بانک"
            ltr
            value={ref}
            onChange={(e) => setRef(e.target.value)}
          />
          <JalaliDatePicker label="تاریخ واریز" value={day} onChange={setDay} />
          <Field label="توضیح (اختیاری)" value={note} onChange={(e) => setNote(e.target.value)} />
          <div className="flex gap-2 sm:col-span-2">
            <Button type="submit" loading={save.isPending}>
              ثبت واریز
            </Button>
            <Button type="button" variant="ghost" onClick={() => setTarget(null)}>
              انصراف
            </Button>
          </div>
          {err || save.error ? (
            <div className="sm:col-span-2">
              <ErrorState message={err ?? errorMessage(save.error)} />
            </div>
          ) : null}
        </form>
      ) : null}
    </Card>
  );
}

function CreditLimitCard() {
  const invalidate = useInvalidateFinance();
  const agencies = useQuery({
    queryKey: ["admin", "agencies", "verified"],
    queryFn: () => api<Page<Agency>>("/admin/agencies?status=verified&page_size=100"),
  });
  const [agencyId, setAgencyId] = useState("");
  const wallet = useQuery({
    queryKey: ["admin", "finance", "wallet", agencyId],
    queryFn: () => api<Wallet>(`/admin/finance/agencies/${agencyId}/wallet`),
    enabled: !!agencyId,
  });
  const [limit, setLimit] = useState("");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      api<Wallet>(`/admin/finance/agencies/${agencyId}/credit-limit`, { method: "PUT", body }),
    onSuccess: () => {
      setLimit("");
      setReason("");
      invalidate();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const rial = limit.trim() === "0" ? 0 : tomanToRial(limit);
    if (!agencyId || rial === null || reason.trim().length < 3) {
      setErr("آژانس، سقف اعتبار و علت تغییر را وارد کنید.");
      return;
    }
    setErr(null);
    save.mutate({ credit_limit: rial, reason: reason.trim() });
  };
  return (
    <Card>
      <CardHeader
        title="سقف اعتبار آژانس"
        description="اجازه می‌دهد آژانس تا این مبلغ بیش از موجودی کیف پول خرید کند. هر تغییر با علت در گزارش ممیزی ثبت می‌شود."
      />
      <CardBody>
        <form onSubmit={submit} className="grid gap-3 sm:grid-cols-2">
          <Select
            label="آژانس"
            value={agencyId}
            onChange={(e) => setAgencyId(e.target.value)}
            options={[
              { value: "", label: "انتخاب کنید" },
              ...(agencies.data?.items ?? []).map((a) => ({ value: a.id, label: a.name_fa })),
            ]}
          />
          <div className="text-sm">
            {wallet.data ? (
              <p className="text-fg-muted pt-6">
                موجودی {money(wallet.data.balance)} · سقف فعلی {money(wallet.data.credit_limit)}
              </p>
            ) : null}
          </div>
          <Field
            label="سقف جدید (تومان)"
            ltr
            inputMode="numeric"
            value={limit}
            onChange={(e) => setLimit(e.target.value)}
          />
          <Field label="علت تغییر" value={reason} onChange={(e) => setReason(e.target.value)} />
          <div className="sm:col-span-2">
            <Button type="submit" loading={save.isPending}>
              ذخیره سقف اعتبار
            </Button>
          </div>
          {err || save.error ? (
            <div className="sm:col-span-2">
              <ErrorState message={err ?? errorMessage(save.error)} />
            </div>
          ) : null}
        </form>
      </CardBody>
    </Card>
  );
}

function EntriesCard() {
  const list = useQuery({
    queryKey: ["admin", "finance", "entries"],
    queryFn: () => api<Page<JournalEntry>>("/admin/finance/entries?page_size=30"),
  });
  return (
    <Card>
      <CardHeader title="اسناد دفتر کل" description="اسناد غیرقابل ویرایش؛ هر سند تراز است." />
      {list.isPending ? (
        <Skeleton className="m-5 h-32" />
      ) : list.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(list.error)} />
        </div>
      ) : list.data.items.length === 0 ? (
        <EmptyState title="هنوز سندی ثبت نشده است" />
      ) : (
        <ul className="divide-border divide-y text-sm">
          {list.data.items.map((e) => (
            <li key={e.id} className="flex flex-col gap-2 px-5 py-3">
              <span className="flex flex-wrap items-center gap-2">
                <span className="ltr inline-block font-medium">{e.reference}</span>
                <Badge tone="neutral">{LEDGER_KIND[e.kind] ?? e.kind}</Badge>
                {e.is_sandbox ? <Badge tone="warning">آزمایشی</Badge> : null}
                <span className="text-fg-muted text-xs">
                  {e.memo} · {formatJalaliDateTime(e.created_at)}
                </span>
              </span>
              <table className="text-xs">
                <thead className="text-fg-muted">
                  <tr>
                    <th className="text-start font-normal">حساب</th>
                    <th className="text-start font-normal">بدهکار</th>
                    <th className="text-start font-normal">بستانکار</th>
                  </tr>
                </thead>
                <tbody>
                  {e.lines.map((l, i) => (
                    <tr key={i}>
                      <td>{l.name_fa}</td>
                      <td>{l.debit ? money(l.debit, e.currency) : ""}</td>
                      <td>{l.credit ? money(l.credit, e.currency) : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

export default function AdminFinancePage() {
  return (
    <div className="flex flex-col gap-6">
      <OverviewCard />
      <div className="grid gap-6 xl:grid-cols-2">
        <RefundsCard />
        <SettlementCard />
      </div>
      <SuppliersCard />
      <CreditLimitCard />
      <EntriesCard />
    </div>
  );
}
