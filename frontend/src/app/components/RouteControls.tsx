import type { Item } from "./ConditionList";
import { PlaceSearch } from "./PlaceSearch";
// 出発地・到着地を保存する小さなシート。条件の一覧の「出発・到着」の行から開く。
import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { useLang } from "../lib/i18n";
import type { RouteSearch } from "../lib/useRouteSearch";
import type { Origin, PlanAction, PlanPayload, RouteOrigin } from "../lib/plan";
import { getCurrentPosition, getOrigins } from "../lib/route";

const kinds = ["trailhead", "michinoeki"];

export function RouteControls({
  route,
  plan,
  onAction,
  openRequest = 0,
  pending = [],
}: {
  route: RouteSearch;
  plan?: PlanPayload;
  onAction?: (action: PlanAction) => void;
  /** 増えるたびにシートを開く（一覧の行から）。 */
  openRequest?: number;
  pending?: Item[];
}) {
  const { t, lang } = useLang();
  const en = lang === "en";
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<Item[]>([]);
  const [separate, setSeparate] = useState<boolean | null>(null);
  const [field, setField] = useState<"origin" | "destination" | null>(null);
  const [origins, setOrigins] = useState<RouteOrigin[]>([]);
  const [error, setError] = useState("");
  const [locating, setLocating] = useState(false);
  const [picking, setPicking] = useState<"origin" | "destination" | null>(null);
  const button = useRef<HTMLElement | null>(null);
  const handled = useRef(openRequest);
  const dialog = useRef<HTMLDivElement>(null);
  const locatingRequest = useRef(0);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const close = () => {
    locatingRequest.current++;
    setLocating(false);
    setOpen(false);
    button.current?.focus();
  };
  useEffect(() => {
    if (openRequest === handled.current) return;
    handled.current = openRequest;
    if (!onAction) return;
    // 閉じたら開く前の場所（「変える」）へ戻す
    button.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setDraft(pending.filter((i) => ["origin", "destination", "destination_same"].includes(i.key)));
    setSeparate(
      pending.some((i) => i.key === "destination_same")
        ? false
        : pending.some((i) => i.key === "destination")
          ? true
          : null,
    );
    setField(plan?.plan_state.origin ? null : "origin");
    setOpen(true);
  }, [openRequest, onAction, plan, pending]);
  useEffect(() => {
    if (!open) return;
    dialog.current?.querySelector<HTMLElement>("button")?.focus();
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        close();
      }
      if (event.key === "Tab") {
        const items = Array.from(dialog.current?.querySelectorAll<HTMLElement>("button:not(:disabled), input") ?? []);
        const first = items[0],
          last = items.at(-1);
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last?.focus();
        }
        if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first?.focus();
        }
      }
    };
    document.addEventListener("keydown", key, true);
    return () => {
      document.removeEventListener("keydown", key, true);
    };
  }, [open]);
  useEffect(() => {
    if (!route.enabled) return;
    let active = true;
    getOrigins().then(
      (list) => {
        if (active) setOrigins(list);
      },
      () => {
        if (active) setError(t("route.err.failed"));
      },
    );
    return () => {
      active = false;
    };
  }, [route.enabled, t]);
  if (!route.enabled) return null;
  const origin = plan?.plan_state.origin;
  const destination = plan?.plan_state.destination ?? origin;
  const same = separate === null ? !plan?.plan_state.destination : !separate;
  const name = (key: "origin" | "destination", point?: Origin | null) => {
    const pending = draft.find((i) => i.key === key);
    if (pending) {
      const found = origins.find((o) => o.id === pending.value);
      return found
        ? en
          ? found.name_en || found.label
          : found.label
        : String(pending.value).startsWith("here:")
          ? t("conditions.here")
          : en
            ? "Map location"
            : "地図で選んだ地点";
    }
    if (!point) return en ? "Not selected" : "未選択";
    if (!en) return point.label;
    return (
      origins.find((o) => o.id === point.ref)?.name_en ||
      (point.kind === "here" ? "current location" : point.ref ? point.label : "Map location")
    );
  };
  const title = en ? "Change route" : "ルートを変更";
  const fieldName = (key: "origin" | "destination") =>
    key === "origin" ? (en ? "Start" : "出発地") : en ? "Destination" : "到着地";
  const save = (key: "origin" | "destination", value: string) => {
    setDraft((old) => [
      ...old.filter((i) => i.key !== key && !(key === "destination" && i.key === "destination_same")),
      { key, value },
    ]);
    setPicking(null);
    setField(null);
    setOpen(true);
  };
  const groupName = (kind: string) =>
    kind === "trailhead" ? (en ? "Trailheads" : "登山口") : en ? "Roadside stations" : "道の駅";
  const filtered = origins.filter((o) => o.id !== "ORG-0017");
  return (
    <div className="route-controls" data-testid="route-controls">
      {picking && (
        <p className="route-pick-hint" role="status">
          {en
            ? `Tap the map to select ${fieldName(picking).toLowerCase()}`
            : `地図をタップして${fieldName(picking)}を選んでください`}{" "}
          <button
            className="route-button"
            onClick={() => {
              route.cancelPicking();
              setPicking(null);
              button.current?.focus();
            }}
          >
            {en ? "Cancel" : "取り消し"}
          </button>
        </p>
      )}
      {open && (
        <div
          className="route-change-backdrop"
          onClick={(e) => {
            if (e.target === e.currentTarget) close();
          }}
        >
          <div ref={dialog} role="dialog" aria-modal="true" aria-label={title} className="route-change-sheet">
            <div className="route-change-heading">
              <strong>{title}</strong>
              <button className="icon-button" aria-label={t("plan.close")} onClick={close}>
                <X size={18} />
              </button>
            </div>
            <button
              className="route-choice"
              onClick={() => {
                setField("origin");
              }}
            >
              {fieldName("origin")}: {name("origin", origin)}
            </button>
            <label className="route-choice">
              <input
                type="checkbox"
                role="switch"
                checked={same}
                onChange={(e) => {
                  if (e.target.checked) {
                    setSeparate(false);
                    setDraft((old) => [
                      ...old.filter((i) => i.key !== "destination" && i.key !== "destination_same"),
                      { key: "destination_same", value: true },
                    ]);
                    setField(null);
                  } else {
                    setSeparate(true);
                    setDraft((old) => old.filter((i) => i.key !== "destination_same"));
                    setField("destination");
                  }
                }}
              />
              {en ? "Same as start" : "出発地と同じ"}
            </label>
            {(!same || field === "destination") && (
              <button className="route-choice" onClick={() => setField("destination")}>
                {fieldName("destination")}: {name("destination", destination)}
              </button>
            )}
            {field && (
              <section aria-label={fieldName(field)}>
                <button
                  className="route-choice"
                  disabled={locating}
                  onClick={() => {
                    void (async () => {
                      const request = ++locatingRequest.current;
                      setLocating(true);
                      const point = await getCurrentPosition();
                      if (!alive.current || request !== locatingRequest.current) return;
                      setLocating(false);
                      if (point) save(field, `here:${point.lat},${point.lon}`);
                      else
                        setError(
                          en
                            ? "Location unavailable. Choose a place or tap the map."
                            : "位置情報が使えません。地点を探すか、地図をタップして選んでください。",
                        );
                    })();
                  }}
                >
                  {en ? "current location" : "現在地"}
                </button>
                <div className="route-candidates">
                  {kinds.map((kind) => {
                    const list = filtered.filter((o) => o.kind === kind);
                    return (
                      list.length > 0 && (
                        <section key={kind}>
                          <h3>{groupName(kind)}</h3>
                          {list.map((o) => (
                            <button
                              key={o.id}
                              className="route-choice"
                              style={{ minHeight: 44 }}
                              onClick={() => save(field, o.id)}
                            >
                              <span>{en ? o.name_en || o.id : o.label}</span>
                              <small>{groupName(kind)}</small>
                            </button>
                          ))}
                        </section>
                      )
                    );
                  })}
                </div>
                <PlaceSearch key={field} onSelect={(p) => save(field, p.id)} />
                <button
                  className="route-choice"
                  onClick={() => {
                    const key = field;
                    route.setPickHandler((point) => {
                      save(key, `tap:${point.lat},${point.lon}`);
                    });
                    route.startPicking();
                    setPicking(key);
                    close();
                  }}
                >
                  {t("route.tap")}
                </button>
              </section>
            )}
            {draft.length > 0 && (
              <button
                type="button"
                className="mt-5 min-h-11 w-full rounded-full bg-primary p-3 font-bold text-primary-foreground"
                disabled={!same && !draft.some((i) => i.key === "destination") && !plan?.plan_state.destination}
                onClick={() => {
                  onAction?.({ kind: "set_conditions", items: draft });
                  close();
                }}
              >
                {t("conditions.apply")}
              </button>
            )}
            {error && <p role="alert">{error}</p>}
          </div>
        </div>
      )}
      {route.warnings.includes("walk_long") && (
        <p role="status" className="route-walk-note">
          {t("route.walk_long")}
        </p>
      )}
      {route.error && (
        <p role="alert" className="route-walk-note">
          {route.error}
        </p>
      )}
    </div>
  );
}
