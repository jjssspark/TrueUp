"use client";

import { useRouter } from "next/navigation";
import { useEffect, useSyncExternalStore } from "react";
import { shouldRefresh } from "@/lib/timeline";
import type { StatusData } from "@/lib/types";
import { DashboardView } from "./DashboardView";

const CLOCK_STEP_MS = 30_000;
const SITE_PARAM = "site";
let fetchedAt = 0;
const siteListeners = new Set<() => void>();

/**
 * 미리 만든 페이지는 만든 시각으로 그려져 있다. 브라우저가 열리면 현재 시각으로 바꿔서
 * 검사가 멈췄는지 다시 계산한다.
 */
export function Dashboard({ data }: { data: StatusData }) {
  useFreshData(data.lastCheckedAt);
  const now = useSyncExternalStore(subscribeClock, readClock, () => Date.parse(data.generatedAt));
  const site = useSyncExternalStore(subscribeSite, readSite, () => null);
  return <DashboardView data={data} now={new Date(now)} site={site} onSiteChange={writeSite} />;
}

function useFreshData(lastCheckedAt: string | null): void {
  const router = useRouter();
  useEffect(() => {
    function refreshIfDue() {
      const now = new Date();
      if (!shouldRefresh(lastCheckedAt, fetchedAt, now)) return;
      fetchedAt = now.getTime();
      router.refresh();
    }
    const timer = setInterval(refreshIfDue, CLOCK_STEP_MS);
    document.addEventListener("visibilitychange", refreshIfDue);
    return () => {
      clearInterval(timer);
      document.removeEventListener("visibilitychange", refreshIfDue);
    };
  }, [lastCheckedAt, router]);
}

function subscribeClock(onChange: () => void): () => void {
  const timer = setInterval(onChange, CLOCK_STEP_MS);
  return () => clearInterval(timer);
}

function readClock(): number {
  return Math.floor(Date.now() / CLOCK_STEP_MS) * CLOCK_STEP_MS;
}

function subscribeSite(onChange: () => void): () => void {
  siteListeners.add(onChange);
  window.addEventListener("popstate", onChange);
  return () => {
    siteListeners.delete(onChange);
    window.removeEventListener("popstate", onChange);
  };
}

function readSite(): string | null {
  return new URLSearchParams(window.location.search).get(SITE_PARAM);
}

function writeSite(site: string | null): void {
  const url = new URL(window.location.href);
  if (site === null) url.searchParams.delete(SITE_PARAM);
  else url.searchParams.set(SITE_PARAM, site);
  window.history.replaceState(null, "", url);
  siteListeners.forEach((notify) => notify());
}
