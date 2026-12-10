"use client";

import { Card, CardBody, Logo } from "@travelnet/ui";
import { OtpLogin } from "@travelnet/ui/app";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { safeNext } from "@/lib/next-path";

function Login() {
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  return (
    <main className="grid min-h-dvh place-items-center p-4">
      <Card className="w-full max-w-sm">
        <CardBody className="flex flex-col gap-6 p-7">
          <Link href="/" className="self-center">
            <Logo />
          </Link>
          <div>
            <h1 className="text-xl font-bold">ورود یا ثبت‌نام</h1>
            <p className="text-fg-muted mt-1 text-sm">با شماره موبایل خود وارد شوید.</p>
          </div>
          <OtpLogin onSuccess={() => router.replace(next)} />
        </CardBody>
      </Card>
    </main>
  );
}

export default function LoginPage() {
  return (
    <Suspense fallback={null}>
      <Login />
    </Suspense>
  );
}
