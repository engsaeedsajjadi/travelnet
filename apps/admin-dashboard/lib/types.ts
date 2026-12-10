import type { Schemas } from "@travelnet/contracts";

export type Agency = Schemas["AgencyOut"];
export type User = Schemas["UserOut"];
export type AuditLog = Schemas["AuditLogOut"];
export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export type Supplier = Schemas["SupplierOut"];
export type Contract = Schemas["ContractOut"];
export type Product = Schemas["ProductOut"];
export type DocumentRow = Schemas["DocumentOut"];
export type Connection = Schemas["ConnectionOut"];
export type Integrations = Schemas["IntegrationsOut"];
export type Rfq = Schemas["RfqOut"];
export type RfqDetail = Schemas["RfqDetailOut"];
export type Partnership = Schemas["PartnershipOut"];
export type Booking = Schemas["BookingOut"];
export type BookingSummary = Schemas["BookingSummaryOut"];
export type FinanceOverview = Schemas["OverviewOut"];
export type JournalEntry = Schemas["EntryOut"];
export type Refund = Schemas["RefundOut"];
export type Payment = Schemas["PaymentOut"];
export type SupplierPositionRow = Schemas["SupplierPositionRow"];
export type Payout = Schemas["PayoutOut"];
export type Wallet = Schemas["WalletOut"];
export type Plan = Schemas["PlanOut"];
export type AdminSubscription = Schemas["AdminSubscriptionRow"];
export type Invoice = Schemas["InvoiceOut"];
export type Ticket = Schemas["TicketOut"];
export type TicketDetail = Schemas["TicketDetailOut"];
export type Dispute = Schemas["DisputeOut"];
export type DisputeDetail = Schemas["DisputeDetailOut"];
