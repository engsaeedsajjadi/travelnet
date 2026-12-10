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
