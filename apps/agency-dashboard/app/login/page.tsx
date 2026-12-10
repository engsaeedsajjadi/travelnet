"use client";

import { Card, CardBody, Logo } from "@travelnet/ui";
import { OtpLogin, api, setSelectedAgency } from "@travelnet/ui/app";
import { useRouter } from "next/navigation";
import type { Membership } from "@/lib/types";

export default function LoginPage() {
  const router = useRouter();
  const after = async () => {
    const mine = await api<Membership[]>("/agencies/mine");
    if (mine.length === 0) return router.replace("/onboarding");
    setSelectedAgency(mine[0]!.agency_id);
    router.replace("/");
  };
  return (
    <main className="bg-midnight-950 grid min-h-dvh place-items-center p-4">
      <Card className="w-full max-w-sm">
        <CardBody className="flex flex-col gap-6 p-7">
          <Logo className="self-center" />
          <div>
            <h1 className="text-xl font-bold">ورود به پنل آژانس</h1>
            <p className="text-fg-muted mt-1 text-sm">
              آژانس جدید هستید؟ پس از ورود، ثبت آژانس را آغاز کنید.
            </p>
          </div>
          <OtpLogin onSuccess={after} />
        </CardBody>
      </Card>
    </main>
  );
}
