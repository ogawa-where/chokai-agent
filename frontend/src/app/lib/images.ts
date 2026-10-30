import { useEffect, useSyncExternalStore } from "react";
import { t } from "./i18n";

let lunchIds: ReadonlySet<string> = new Set();
let lunchRequest: Promise<void> | undefined;
let ids: ReadonlySet<string> = new Set();
let request: Promise<void> | undefined;
const listeners = new Set<() => void>();

/** Load once, including on failure: unavailable illustrations never block a plan. */
export function loadImageManifest(): Promise<void> {
  request ??= (async () => {
    try {
      const response = await fetch("/images/activities/manifest.json");
      if (!response.ok) return;
      const data: unknown = await response.json();
      if (!data || typeof data !== "object" || Array.isArray(data)) return;
      ids = new Set(
        Object.entries(data)
          .filter(
            ([id, entry]) =>
              /^ACT-[A-Za-z0-9-]+$/.test(id) &&
              entry &&
              typeof entry === "object" &&
              "alt" in entry &&
              typeof entry.alt === "string" &&
              !("ok" in entry && entry.ok === false),
          )
          .map(([id]) => id),
      );
      listeners.forEach((listener) => listener());
    } catch {
      // Static assets are optional; keep the existing text-only experience.
    }
  })();
  return request;
}

export function activityImage(
  id: string | null | undefined,
): { url: string; alt: string } | null {
  return id && ids.has(id)
    ? { url: `/images/activities/${id}.jpg`, alt: t("image.ai_generated") }
    : null;
}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};
const snapshot = () => `${[...ids].join(",")}|${[...lunchIds].join(",")}`;

export function useImageManifest(): void {
  useSyncExternalStore(subscribe, snapshot, snapshot);
  useEffect(() => {
    void loadImageManifest();
    void loadLunchImageManifest();
  }, []);
}

export function loadLunchImageManifest(): Promise<void> {
  lunchRequest ??= (async () => {
    try {
      const response = await fetch("/images/lunch/manifest.json");
      if (!response.ok) return;
      const data: unknown = await response.json();
      if (!data || typeof data !== "object" || Array.isArray(data)) return;
      lunchIds = new Set(Object.entries(data).filter(([id, entry]) =>
        /^LUNCH-[0-9]+$/.test(id) && entry && typeof entry === "object" &&
        "alt" in entry && typeof entry.alt === "string" &&
        !("ok" in entry && entry.ok === false),
      ).map(([id]) => id));
      listeners.forEach(listener => listener());
    } catch {
      // Optional illustrations may be installed after deployment.
    }
  })();
  return lunchRequest;
}

export function lunchImage(id: string | null | undefined): { url: string; alt: string } | null {
  return id && lunchIds.has(id)
    ? { url: `/images/lunch/${id}.jpg`, alt: t("image.ai_generated") }
    : null;
}
