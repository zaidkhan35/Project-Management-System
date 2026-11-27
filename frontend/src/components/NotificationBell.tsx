import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Bell } from "lucide-react";
import { Link } from "react-router-dom";
import { useApp } from "../lib/context";
import { request } from "../services/api";
import { Drawer, useToast } from "./ui";
import { NotificationCenter } from "./NotificationCenter";
import type { Row } from "../services/types";
export function NotificationBell() {
  const a = useApp(),
    [open, setOpen] = useState(false),
    toast = useToast(),
    seen = useRef<number | null>(null);
  const count = useQuery({
    queryKey: ["notification-count", a.data.user.id],
    queryFn: ({ signal }) =>
      request("/notifications/unread-count", "GET", undefined, signal),
    refetchInterval: 30000,
  });
  const latest = useQuery({
    queryKey: ["notification-latest", a.data.user.id],
    queryFn: ({ signal }) =>
      request<Row[]>(
        "/notifications?limit=20&offset=0",
        "GET",
        undefined,
        signal,
      ),
    refetchInterval: 30000,
  });
  useEffect(() => {
    if (!latest.data) return;
    const high = Math.max(0, ...latest.data.map((n) => n.id));
    if (seen.current !== null) {
      const fresh = latest.data.filter(
        (n) => n.id > seen.current! && !n.read_at,
      );
      if (fresh.length)
        toast(
          fresh.length === 1
            ? fresh[0].message
            : `${fresh.length} new updates in your inbox.`,
        );
    }
    seen.current = high;
  }, [latest.data, toast]);
  const unread = count.data?.unread_count ?? 0;
  return (
    <>
      <button
        className="icon-button bell"
        aria-label={`Notifications, ${unread} unread`}
        onClick={() => setOpen(true)}
      >
        <Bell size={20} />
        {unread > 0 && <span className="tab-count urgent">{unread}</span>}
      </button>
      <Drawer
        open={open}
        onClose={() => setOpen(false)}
        title="Notifications"
        description="Updates intended for you"
      >
        <Link to="/inbox" onClick={() => setOpen(false)}>
          Open full inbox →
        </Link>
        <NotificationCenter onNavigate={() => setOpen(false)} />
      </Drawer>
    </>
  );
}
