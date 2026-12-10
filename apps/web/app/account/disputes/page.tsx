import { DisputesView } from "@travelnet/ui/app";
import { AccountShell } from "@/components/account-shell";

export default function CustomerDisputesPage() {
  return (
    <AccountShell>
      <DisputesView tenant="customer" />
    </AccountShell>
  );
}
