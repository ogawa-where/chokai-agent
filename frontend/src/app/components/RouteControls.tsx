// 地図の手段切替と、出発地・到着地を保存する小さなシート。
import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { useLang } from "../lib/i18n";
import type { RouteSearch } from "../lib/useRouteSearch";
import type { Origin, PlanAction, PlanPayload, RouteOrigin } from "../lib/plan";
import { getCurrentPosition, getOrigins } from "../lib/route";

export const normalizePlace = (value: string) =>
  value
    .normalize("NFKC")
    .toLowerCase()
    .replace(/[ァ-ヶ]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0x60));
const kinds = ["michinoeki", "office", "trailhead", "station", "facility"];

export function RouteControls({
  route,
  plan,
  onAction,
}: {
  route: RouteSearch;
  plan?: PlanPayload;
  onAction?: (action: PlanAction) => void;
}) {
  const { t, lang } = useLang();
  const en = lang === "en";
  const [open, setOpen] = useState(false);
  const [separate, setSeparate] = useState<boolean | null>(null);
  const [field, setField] = useState<"origin" | "destination" | null>(null);
  const [query, setQuery] = useState("");
  const [origins, setOrigins] = useState<RouteOrigin[]>([]);
  const [error, setError] = useState("");
  const [locating, setLocating] = useState(false);
  const [picking, setPicking] = useState<"origin" | "destination" | null>(null);
  const button = useRef<HTMLButtonElement>(null);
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
    if (!open) return;
    dialog.current?.querySelector<HTMLElement>("button")?.focus();
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        close();
      }
      if (event.key === "Tab") {
        const items = Array.from(
          dialog.current?.querySelectorAll<HTMLElement>("button:not(:disabled), input") ??
            [],
        );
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
  const name = (point?: Origin | null) => {
    if (!point) return en ? "Not selected" : "未選択";
    if (!en) return point.label;
    return (
      origins.find((o) => o.id === point.ref)?.name_en ||
      (point.kind === "here"
        ? "current location"
        : point.ref
          ? "Selected place"
          : "Map location")
    );
  };
  const title = en ? "Change route" : "ルートを変更";
  const fieldName = (key: "origin" | "destination") =>
    key === "origin" ? (en ? "Start" : "出発地") : en ? "Destination" : "到着地";
  const save = (key: "origin" | "destination", value: string) => {
    onAction?.({ kind: "set_condition", key, value });
    setPicking(null);
    close();
  };
  const groupName = (kind: string) =>
    (en
      ? [
          "Roadside stations",
          "City and town halls",
          "Trailheads",
          "Stations",
          "Facilities",
        ]
      : ["道の駅", "市役所・町役場", "登山口", "駅", "施設"])[
      Math.max(0, kinds.indexOf(kind))
    ];
  const filtered = origins.filter((o) =>
    [o.label, o.name_en ?? "", ...(o.aliases ?? [])].some((v) =>
      normalizePlace(v).includes(normalizePlace(query)),
    ),
  );
  return (
    <div className="route-controls" data-testid="route-controls">
      <div className="route-summary">
        {origin && <span>
          {!plan?.plan_state.destination ||
          (destination?.lat === origin.lat && destination?.lon === origin.lon)
            ? en ? origin.kind === "here" ? "Round trip from your current location" : `Start & finish: ${name(origin)}` : `${name(origin)}発着`
            : en ? `Start: ${name(origin)} · Finish: ${name(destination)}` : `${name(origin)}発・${name(destination)}着`}
        </span>}
        {onAction && (
          <button
            ref={button}
            className={origin ? "route-button" : "route-button route-required"}
            onClick={() => {
              setSeparate(null);
              setField(origin ? null : "origin");
              setQuery("");
              setOpen(true);
            }}
          >
            {origin ? title : en ? "Choose where you start" : "出発地を選んでください"}
          </button>
        )}
      </div>
      <div className="route-mode-row">
        <div className="route-segments" role="radiogroup" aria-label={en ? "Travel mode" : "移動手段"}>
          {(["driving", "foot"] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              role="radio"
              aria-checked={route.profile === mode}
              tabIndex={route.profile === mode ? 0 : -1}
              onClick={() => route.setProfile(mode)}
              onKeyDown={(event) => {
                if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(event.key)) return;
                event.preventDefault();
                const next = event.key === "Home" ? "driving" : event.key === "End" ? "foot" : mode === "driving" ? "foot" : "driving";
                route.setProfile(next);
                const radios = event.currentTarget.parentElement?.querySelectorAll<HTMLButtonElement>('[role="radio"]');
                radios?.[next === "driving" ? 0 : 1].focus();
              }}
            >
              {t(mode === "foot" ? "route.mode_walk" : "route.mode_car")}
            </button>
          ))}
        </div>
      </div>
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
          <div
            ref={dialog}
            role="dialog"
            aria-modal="true"
            aria-label={title}
            className="route-change-sheet"
          >
            <div className="route-change-heading">
              <strong>{title}</strong>
              <button
                className="icon-button"
                aria-label={t("plan.close")}
                onClick={close}
              >
                <X size={18} />
              </button>
            </div>
            <button
              className="route-choice"
              onClick={() => {
                setField("origin");
                setQuery("");
              }}
            >
              {fieldName("origin")}: {name(origin)}
            </button>
            <label className="route-choice">
              <input
                type="checkbox"
                role="switch"
                checked={same}
                onChange={(e) => {
                  if (e.target.checked) {
                    setSeparate(false);
                    onAction?.({
                      kind: "set_condition",
                      key: "destination_same",
                      value: true,
                    });
                    setField(null);
                  } else {
                    setSeparate(true);
                    setField("destination");
                    setQuery("");
                  }
                }}
              />
              {en ? "Same as start" : "出発地と同じ"}
            </label>
            {(!same || field === "destination") && (
              <button className="route-choice" onClick={() => setField("destination")}>
                {fieldName("destination")}: {name(destination)}
              </button>
            )}
            {field && (
              <section aria-label={fieldName(field)}>
                <label>
                  {en ? "Search by name" : "名前で探す"}
                  <input
                    autoFocus
                    type="search"
                    className="route-search-input"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                  />
                </label>
                <button
                  className="route-choice"
                  disabled={locating}
                  onClick={async () => {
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
                  }}
                >
                  {en ? "current location" : "現在地"}
                </button>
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
              </section>
            )}
            {error && <p role="alert">{error}</p>}
          </div>
        </div>
      )}
      {route.warnings.includes("walk_long") && (
        <p role="status" className="route-walk-note">{t("route.walk_long")}</p>
      )}
      {route.error && <p role="alert">{route.error}</p>}
    </div>
  );
}
