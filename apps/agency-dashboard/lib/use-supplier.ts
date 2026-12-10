"use client";

import { isApiError } from "@travelnet/contracts";
import { api } from "@travelnet/ui/app";
import { useQuery } from "@tanstack/react-query";
import type { City, Supplier } from "./types";

export function useCurrentSupplier() {
  return useQuery({
    queryKey: ["supplier", "current"],
    queryFn: () => api<Supplier>("/suppliers/current", { supplier: true }),
    retry: (n, e) => !isApiError(e) && n < 2,
  });
}

export function useCities() {
  return useQuery({
    queryKey: ["reference", "cities"],
    queryFn: () => api<City[]>("/reference/cities"),
    staleTime: Infinity,
  });
}
