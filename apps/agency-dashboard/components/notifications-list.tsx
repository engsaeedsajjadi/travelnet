"use client";

import { formatJalaliDateTime } from "@travelnet/shared";
import { Button, Card, CardHeader, EmptyState, ErrorState, Skeleton } from "@travelnet/ui";
import { api, errorMessage } from "@travelnet/ui/app";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import type { NotificationPage } from "@/lib/types";

/** In-app notifications for the current agency or supplier. */
export function NotificationsList({ side }: { side: "agency" | "supplier" }) {
  const qc = useQueryClient();
  const base =
    side === "agency" ? "/agencies/current/notifications" : "/suppliers/current/notifications";
  const scope = side === "agency" ? { agency: true } : { supplier: true };
  const key = [side, "notifications"];
  const list = useQuery({
    queryKey: key,
    queryFn: () => api<NotificationPage>(`${base}?page_size=50`, scope),
  });
  const read = useMutation({
    mutationFn: (id: string | null) =>
      api(`${base}/read`, { method: "POST", body: { id }, ...scope }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });

  return (
    <Card>
      <CardHeader
        title="اعلان‌ها"
        description={
          list.data ? `${list.data.unread.toLocaleString("fa-IR")} اعلان خوانده‌نشده` : undefined
        }
        action={
          list.data?.unread ? (
            <Button size="sm" variant="secondary" onClick={() => read.mutate(null)}>
              همه خوانده شد
            </Button>
          ) : undefined
        }
      />
      {list.isPending ? (
        <Skeleton className="m-5 h-24" />
      ) : list.error ? (
        <div className="p-5">
          <ErrorState message={errorMessage(list.error)} onRetry={() => list.refetch()} />
        </div>
      ) : list.data.items.length === 0 ? (
        <EmptyState title="اعلانی ندارید" />
      ) : (
        <ul className="divide-border divide-y">
          {list.data.items.map((n) => (
            <li key={n.id} className="flex items-start gap-3 px-5 py-3">
              <span
                aria-label={n.read_at ? "خوانده شده" : "خوانده نشده"}
                className={`mt-2 size-2 shrink-0 rounded-full ${n.read_at ? "bg-border" : "bg-accent"}`}
              />
              <div className="flex-1">
                <p className={n.read_at ? "" : "font-medium"}>
                  {n.link ? (
                    <Link
                      href={n.link}
                      className="hover:underline"
                      onClick={() => !n.read_at && read.mutate(n.id)}
                    >
                      {n.title}
                    </Link>
                  ) : (
                    n.title
                  )}
                </p>
                {n.body ? <p className="text-fg-muted text-sm">{n.body}</p> : null}
                <p className="text-fg-muted text-xs">{formatJalaliDateTime(n.created_at)}</p>
              </div>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
