"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { isValidIrMobile, toLatinDigits, toPersianDigits } from "@travelnet/shared";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { Button } from "../components/button";
import { Field } from "../components/field";
import { ErrorState, SandboxNotice } from "../components/states";
import { authCall, errorMessage } from "./api";

export const mobileSchema = z.object({
  mobile: z.string().refine(isValidIrMobile, "شماره موبایل معتبر نیست (مثال: ۰۹۱۲۱۲۳۴۵۶۷)"),
});
export const codeSchema = z.object({
  code: z
    .string()
    .transform(toLatinDigits)
    .refine((v) => /^\d{6}$/.test(v), "کد ۶ رقمی را وارد کنید"),
});

interface VerifyResult {
  is_new_user: boolean;
  mfa_verified: boolean;
}

export function OtpLogin({ onSuccess }: { onSuccess: (r: VerifyResult) => void }) {
  const [step, setStep] = useState<"mobile" | "code">("mobile");
  const [mobile, setMobile] = useState("");
  const [sandbox, setSandbox] = useState(false);
  const [expires, setExpires] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const mobileForm = useForm<z.input<typeof mobileSchema>>({ resolver: zodResolver(mobileSchema) });
  const codeForm = useForm<z.input<typeof codeSchema>, unknown, z.output<typeof codeSchema>>({
    resolver: zodResolver(codeSchema),
  });

  const requestCode = mobileForm.handleSubmit(async ({ mobile: m }) => {
    setError(null);
    try {
      const r = await authCall<{ expires_in: number; sms_provider_is_sandbox: boolean }>(
        "otp/request",
        { mobile: toLatinDigits(m) },
      );
      setMobile(toLatinDigits(m));
      setSandbox(r.sms_provider_is_sandbox);
      setExpires(r.expires_in);
      setStep("code");
    } catch (e) {
      setError(errorMessage(e));
    }
  });

  const verify = codeForm.handleSubmit(async ({ code }) => {
    setError(null);
    try {
      onSuccess(await authCall<VerifyResult>("otp/verify", { mobile, code }));
    } catch (e) {
      setError(errorMessage(e));
    }
  });

  return (
    <div className="flex flex-col gap-5">
      {error ? <ErrorState message={error} /> : null}
      {step === "mobile" ? (
        <form onSubmit={requestCode} className="flex flex-col gap-4" noValidate>
          <Field
            label="شماره موبایل"
            placeholder="۰۹۱۲ ۱۲۳ ۴۵۶۷"
            inputMode="tel"
            autoComplete="tel"
            ltr
            error={mobileForm.formState.errors.mobile?.message}
            {...mobileForm.register("mobile")}
          />
          <Button type="submit" size="lg" loading={mobileForm.formState.isSubmitting}>
            دریافت کد تایید
          </Button>
        </form>
      ) : (
        <form onSubmit={verify} className="flex flex-col gap-4" noValidate>
          <p className="text-fg-muted text-sm">
            کد ۶ رقمی ارسال شده به <span className="ltr text-fg font-medium">{mobile}</span> را وارد
            کنید. اعتبار کد {toPersianDigits(Math.round(expires / 60))} دقیقه است.
          </p>
          {sandbox ? (
            <SandboxNotice>
              سرویس پیامک واقعی متصل نیست؛ کد فقط در لاگ سرور محیط توسعه نوشته می‌شود.
            </SandboxNotice>
          ) : null}
          <Field
            label="کد تایید"
            inputMode="numeric"
            autoComplete="one-time-code"
            maxLength={6}
            ltr
            error={codeForm.formState.errors.code?.message}
            {...codeForm.register("code")}
          />
          <Button type="submit" size="lg" loading={codeForm.formState.isSubmitting}>
            ورود
          </Button>
          <button
            type="button"
            className="text-accent text-sm hover:underline"
            onClick={() => setStep("mobile")}
          >
            تغییر شماره موبایل
          </button>
        </form>
      )}
    </div>
  );
}
