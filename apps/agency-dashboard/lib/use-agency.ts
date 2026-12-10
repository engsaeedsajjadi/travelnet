"use client";

import { isApiError } from "@travelnet/contracts";
import { api } from "@travelnet/ui/app";
import { useQuery } from "@tanstack/react-query";
import type { Agency } from "./types";

export function useCurrentAgency() {
  return useQuery({
    queryKey: ["agency", "current"],
    queryFn: () => api<Agency>("/agencies/current", { agency: true }),
    retry: (n, e) => !isApiError(e) && n < 2,
  });
}
