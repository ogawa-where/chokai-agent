import { useEffect, useId, useState } from "react";
import { useLang } from "../lib/i18n";
import { searchPlaces, type Place } from "../lib/route";

// A typed query never becomes a condition: only a selected search result does.
export function PlaceSearch({
  onSelect,
  disabled = false,
}: {
  onSelect: (place: Place) => void;
  disabled?: boolean;
}) {
  const { lang, t } = useLang();
  const en = lang === "en";
  const id = useId();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Place[]>([]);
  const [active, setActive] = useState(-1);
  const [status, setStatus] = useState("");
  const [selected, setSelected] = useState("");
  useEffect(() => {
    let current = true;
    setResults([]);
    setActive(-1);
    setStatus("");
    if (query.normalize("NFKC").trim().length < 2) return;
    const timer = setTimeout(() => {
      setStatus(en ? "Searching…" : "検索中…");
      void searchPlaces(query).then(
        (list) => {
          if (!current) return;
          if (!Array.isArray(list)) {
            setResults([]);
            setStatus(en
              ? `${list.out_of_area} is outside the supported area (Mount Chokai area only).`
              : `${list.out_of_area}は対象の範囲外です（鳥海山周辺のみ）`);
            return;
          }
          setResults(list);
          setStatus(
            list.length
              ? ""
              : en
                ? "No places found. Try a facility, station or area name."
                : "見つかりませんでした。別の言い方（施設名・駅名・地名）で探してください",
          );
        },
        () => {
          if (current)
            setStatus(
              en
                ? "Search unavailable. Please try again."
                : "検索できませんでした。もう一度お試しください。",
            );
        },
      );
    }, 250);
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [query, en]);
  const choose = (place: Place) => {
    onSelect(place);
    setSelected(place.label);
    setQuery("");
  };
  return (
    <div className="mt-4 w-full min-w-0">
      <label htmlFor={id}>{en ? "Search for another place" : "ほかの場所を探す"}</label>
      <input
        id={id}
        type="search"
        role="combobox"
        aria-autocomplete="list"
        aria-expanded={results.length > 0}
        aria-controls={`${id}-list`}
        aria-activedescendant={active >= 0 ? `${id}-${active}` : undefined}
        disabled={disabled}
        placeholder={t("chat.place_search_placeholder")}
        className="route-search-input w-full min-h-11 bg-input-background text-foreground"
        value={query}
        onChange={(e) => {
          setQuery(e.target.value);
          setSelected("");
        }}
        onKeyDown={(e) => {
          if (e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return;
          if (e.key === "Enter") {
            e.preventDefault();
            if (active >= 0 && results[active]) choose(results[active]);
          }
          if ((e.key === "ArrowDown" || e.key === "ArrowUp") && results.length) {
            e.preventDefault();
            setActive((i) =>
              e.key === "ArrowDown"
                ? (i + 1) % results.length
                : (i <= 0 ? results.length : i) - 1,
            );
          }
          if (e.key === "Escape") {
            setQuery("");
          }
        }}
      />
      <div id={`${id}-list`} role="listbox" aria-label={en ? "Places" : "場所の候補"}>
        {results.map((p, i) => (
          <button
            key={p.id}
            id={`${id}-${i}`}
            type="button"
            role="option"
            aria-selected={active === i}
            disabled={disabled}
            className={`route-choice w-full min-h-11 text-left ${active === i ? "bg-accent" : ""}`}
            onClick={() => choose(p)}
          >
            <span>{p.label}</span>
            <small>
              {p.category}
              {p.municipality ? ` · ${p.municipality}` : ""}
            </small>
          </button>
        ))}
      </div>
      {(status || selected) && <p role="status" style={{ fontSize: "0.875rem" }}>{status || selected}</p>}
    </div>
  );
}
