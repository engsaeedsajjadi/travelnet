import { z } from "zod";

const optional = (max: number) => z.string().trim().max(max).optional().or(z.literal(""));

export const agencySchema = z.object({
  name_fa: z.string().trim().min(2, "نام آژانس را وارد کنید").max(200),
  slug: z
    .string()
    .trim()
    .toLowerCase()
    .regex(
      /^[a-z0-9](?:[a-z0-9-]{1,78}[a-z0-9])$/,
      "فقط حروف انگلیسی کوچک، عدد و خط تیره (حداقل ۳ کاراکتر)",
    ),
  legal_name: z.string().trim().min(2, "نام حقوقی را وارد کنید").max(300),
  national_id: z
    .string()
    .trim()
    .regex(/^(\d{11})?$/, "شناسه ملی ۱۱ رقم است")
    .optional(),
  license_number: optional(64),
  city: optional(120),
  phone: optional(32),
});

export type AgencyForm = z.infer<typeof agencySchema>;

/** Drops empty optional strings so the API receives null-free, minimal payloads. */
export function toAgencyPayload(f: AgencyForm): Record<string, string> {
  return Object.fromEntries(
    Object.entries(f).filter(([, v]) => typeof v === "string" && v.trim() !== ""),
  ) as Record<string, string>;
}
