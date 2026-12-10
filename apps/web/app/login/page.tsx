"use client";

import { Card, CardBody, Logo } from "@travelnet/ui";
import { OtpLogin } from "@travelnet/ui/app";
import Link from "next/link";
import { useRouter } from "next/navigation";

export default function LoginPage() {
  const router = useRouter();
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
          <OtpLogin onSuccess={() => router.replace("/account")} />
        </CardBody>
      </Card>
    </main>
  );
}
