import { TicketsView } from "@travelnet/ui/app";
import { AccountShell } from "@/components/account-shell";

export default function CustomerSupportPage() {
  return (
    <AccountShell>
      <TicketsView tenant="customer" />
    </AccountShell>
  );
}
