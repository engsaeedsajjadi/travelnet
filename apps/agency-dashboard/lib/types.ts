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
