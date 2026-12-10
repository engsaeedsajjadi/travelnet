"use client";

import { formatJalaliDate } from "@travelnet/shared";
import { Badge, Button, Card, CardHeader, ErrorState, Skeleton } from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Search } from "lucide-react";
import { useDeferredValue, useState } from "react";
import type { Page, User } from "@/lib/types";

export default function UsersPage() {
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const dq = useDeferredValue(q);
  const list = useQuery({
    queryKey: ["admin-users", dq],
    queryFn: () =>
      api<Page<User>>(`/admin/users?page_size=50${dq ? `&q=${encodeURIComponent(dq)}` : ""}`),
    placeholderData: keepPreviousData,
  });
  const setStatus = useMutation({
    mutationFn: (v: { id: string; action: "suspend" | "reactivate"; reason: string }) =>
      api<User>(`/admin/users/${v.id}/${v.action}`, { method: "POST", body: { reason: v.reason } }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-users"] }),
  });
  const act = (u: User, action: "suspend" | "reactivate") => {
    const reason = window.prompt("دلیل را بنویسید (در گزارش ممیزی ثبت می‌شود):");
    if (reason && reason.trim().length >= 3)
      setStatus.mutate({ id: u.id, action, reason: reason.trim() });
  };
  return (
    <Card>
      <CardHeader
        title="کاربران"
        action={
          <label className="border-border flex h-9 items-center gap-2 rounded-md border px-3">
            <Search className="text-fg-muted size-4" aria-hidden />
            <input
              aria-label="جستجوی کاربر"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="موبایل، نام یا ایمیل"
              className="w-48 bg-transparent text-sm outline-none"
            />
          </label>
        }
      />
      {setStatus.error ? (
        <div className="px-5 pt-4">
          <ErrorState message={errorMessage(setStatus.error)} />
        </div>
      ) : null}
      {list.isPending ? (
        <div className="p-5">
          <Skeleton className="h-40" />
        </div>
      ) : list.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(list.error)} />
        </div>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-surface-muted text-fg-muted">
              <tr>
                <th className="px-5 py-3 text-start font-medium">نام</th>
                <th className="px-5 py-3 text-start font-medium">موبایل</th>
                <th className="px-5 py-3 text-start font-medium">نقش سامانه</th>
                <th className="px-5 py-3 text-start font-medium">عضویت</th>
                <th className="px-5 py-3 text-start font-medium">وضعیت</th>
                <th className="px-5 py-3" />
              </tr>
            </thead>
            <tbody className="divide-border divide-y">
              {list.data.items.map((u) => (
                <tr key={u.id}>
                  <td className="px-5 py-3">{u.full_name ?? "—"}</td>
                  <td className="ltr px-5 py-3 text-start">{u.mobile}</td>
                  <td className="ltr px-5 py-3 text-start text-xs">
                    {u.platform_roles?.join(", ") || "—"}
                  </td>
                  <td className="px-5 py-3 whitespace-nowrap">{formatJalaliDate(u.created_at)}</td>
                  <td className="px-5 py-3">
                    <Badge tone={u.status === "active" ? "success" : "danger"}>
                      {u.status === "active" ? "فعال" : "تعلیق"}
                    </Badge>
                  </td>
                  <td className="px-5 py-3 text-end">
                    {u.status === "active" ? (
                      <Button size="sm" variant="ghost" onClick={() => act(u, "suspend")}>
                        تعلیق
                      </Button>
                    ) : (
                      <Button size="sm" variant="ghost" onClick={() => act(u, "reactivate")}>
                        فعال‌سازی
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
