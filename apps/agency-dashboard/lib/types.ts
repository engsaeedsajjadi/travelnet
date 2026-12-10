import type { Schemas } from "@travelnet/contracts";

export type Agency = Schemas["AgencyOut"];
export type Membership = Schemas["MembershipOut"];
export type Branch = Schemas["BranchOut"];
export type Member = Schemas["MemberOut"];
export type AuditLog = Schemas["AuditLogOut"];
export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export const ROLE_LABELS: Record<string, string> = {
  agency_owner: "مدیرعامل",
  agency_manager: "مدیر",
  agency_agent: "کارشناس فروش",
  agency_accountant: "حسابدار",
};

export type Supplier = Schemas["SupplierOut"];
export type SupplierMembership = Schemas["SupplierMembershipOut"];
export type Capability = Schemas["CapabilityOut"];
export type Contract = Schemas["ContractOut"];
export type Product = Schemas["ProductOut"];
export type InventoryRow = Schemas["InventoryOut"];
export type PricingRule = Schemas["PricingRuleOut"];
export type Connection = Schemas["ConnectionOut"];
export type ProviderAdapter = Schemas["ProviderAdapterOut"];
export type DocumentRow = Schemas["DocumentOut"];
export type City = Schemas["CityOut"];
export type Province = Schemas["ProvinceOut"];

export const SUPPLIER_KINDS: Record<string, string> = {
  hotel: "هتل / اقامتگاه",
  airline: "ایرلاین",
  airline_distributor: "توزیع‌کننده بلیت هواپیما",
  rail: "شرکت ریلی",
  bus: "شرکت مسافربری",
  tour_operator: "تورگردان",
  transfer: "ترانسفر",
  agency: "آژانس (به‌عنوان تأمین‌کننده)",
};

export const SUPPLIER_ROLE_LABELS: Record<string, string> = {
  supplier_owner: "مدیر تأمین‌کننده",
  supplier_manager: "مدیر محصولات",
  supplier_operator: "کارشناس موجودی",
};

export type Partnership = Schemas["PartnershipOut"];
export type SupplierDirectoryEntry = Schemas["SupplierDirectoryOut"];
export type AgencyDirectoryEntry = Schemas["AgencyDirectoryOut"];
export type Rfq = Schemas["RfqOut"];
export type RfqDetail = Schemas["RfqDetailOut"];
export type SupplierRfq = Schemas["SupplierRfqOut"];
export type Offer = Schemas["OfferOut"];
export type PriceLock = Schemas["PriceLockOut"];
export type Notification = Schemas["NotificationOut"];
export type NotificationPage = Schemas["NotificationPage"];
export type AcceptOut = Schemas["AcceptOut"];
export type Booking = Schemas["BookingOut"];
export type BookingSummary = Schemas["BookingSummaryOut"];
export type CancellationQuote = Schemas["CancellationQuoteOut"];
export type PassengerDocument = Schemas["PassengerDocumentOut"];
export type AvailabilityRow = Schemas["AvailabilityOut"];
export type Quote = Schemas["QuoteOut"];
export type Wallet = Schemas["WalletOut"];
export type Payment = Schemas["PaymentOut"];
export type PaymentStart = Schemas["PaymentStartOut"];
export type PayResult = Schemas["PayOut"];
export type StatementLine = Schemas["StatementLineOut"];
export type SupplierPosition = Schemas["SupplierPositionOut"];
export type Payout = Schemas["PayoutOut"];

export type Plan = Schemas["PlanOut"];
export type SubscriptionSummary = Schemas["SubscriptionSummaryOut"];
export type Invoice = Schemas["InvoiceOut"];
export type InvoicePay = Schemas["InvoicePayOut"];
export type Customer = Schemas["CustomerOut"];
export type CustomerDetail = Schemas["CustomerDetailOut"];
export type CrmActivity = Schemas["ActivityOut"];
export type CrmTask = Schemas["TaskOut"];
export type Ticket = Schemas["TicketOut"];
export type TicketDetail = Schemas["TicketDetailOut"];
export type Dispute = Schemas["DisputeOut"];
export type DisputeDetail = Schemas["DisputeDetailOut"];
export type AgencyDashboard = Schemas["AgencyDashboardOut"];
