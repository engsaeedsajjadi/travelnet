"use client";

import { Button, Card, CardBody, ErrorState, Field, Logo } from "@travelnet/ui";
import { OtpLogin, api, errorMessage } from "@travelnet/ui/app";
import { isApiError } from "@travelnet/contracts";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";
import type { User } from "@/lib/types";

type Step = "otp" | "mfa_verify" | "mfa_enrol";

export default function AdminLoginPage() {
  const router = useRouter();
  const [step, setStep] = useState<Step>("otp");
  const [error, setError] = useState<string | null>(null);
  const [enrol, setEnrol] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);

  const afterOtp = async () => {
    setError(null);
    const me = await api<User>("/users/me");
    if (!me.platform_roles?.length) {
      setError("این حساب دسترسی مدیریتی ندارد.");
      await fetch("/bff/auth/logout", { method: "POST" });
      return;
    }
    try {
      await api("/admin/agencies?page_size=1");
      router.replace("/");
    } catch (e) {
      if (isApiError(e) && e.code === "mfa_required") {
        if (me.mfa_enabled) setStep("mfa_verify");
        else {
          setEnrol(await api("/auth/mfa/setup", { method: "POST" }));
          setStep("mfa_enrol");
        }
      } else setError(errorMessage(e));
    }
  };

  const submitTotp = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api(step === "mfa_enrol" ? "/auth/mfa/enable" : "/auth/mfa/verify", {
        method: "POST",
        body: { code },
      });
      router.replace("/");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="bg-midnight-950 grid min-h-dvh place-items-center p-4">
      <Card className="w-full max-w-md">
        <CardBody className="flex flex-col gap-6 p-7">
          <Logo className="self-center" />
          <h1 className="text-xl font-bold">ورود مدیران سامانه</h1>
          {error ? <ErrorState message={error} /> : null}
          {step === "otp" ? (
            <OtpLogin onSuccess={() => void afterOtp()} />
          ) : (
            <form onSubmit={submitTotp} className="flex flex-col gap-4">
              {step === "mfa_enrol" && enrol ? (
                <div className="flex flex-col gap-2 text-sm leading-7">
                  <p>
                    ورود دومرحله‌ای برای مدیران الزامی است. کلید زیر را در برنامه احراز هویت (TOTP)
                    ثبت کنید:
                  </p>
                  <code className="ltr bg-surface-muted rounded-md p-3 text-center font-mono tracking-widest select-all">
                    {enrol.secret}
                  </code>
                  <details className="text-fg-muted text-xs">
                    <summary>نشانی otpauth</summary>
                    <code className="ltr block break-all">{enrol.otpauth_uri}</code>
                  </details>
                </div>
              ) : (
                <p className="text-fg-muted text-sm">کد ۶ رقمی برنامه احراز هویت را وارد کنید.</p>
              )}
              <Field
                label="کد احراز هویت"
                ltr
                inputMode="numeric"
                maxLength={6}
                value={code}
                onChange={(e) => setCode(e.target.value)}
              />
              <Button type="submit" size="lg" loading={busy} disabled={!/^\d{6}$/.test(code)}>
                تایید
              </Button>
            </form>
          )}
        </CardBody>
      </Card>
    </main>
  );
}
