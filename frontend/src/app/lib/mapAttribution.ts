import { t } from "./i18n";
import type { Map } from "leaflet";
let attributionId = 0;

/** Keep Leaflet's live source list, including asynchronous basemap changes. */
export function installMapAttribution(map: Map, label: () => string) {
  const text = map.attributionControl.getContainer?.();
  if (!text?.parentElement) return () => {};
  const wrapper = document.createElement("div");
  wrapper.className = "leaflet-control plan-map-attribution";
  text.before(wrapper);
  wrapper.append(text);
  text.classList.remove("leaflet-control");
  text.classList.add("plan-map-attribution-card");
  text.id = `plan-map-attribution-${++attributionId}`;
  const wrapText = () => {
    if (text.firstElementChild?.classList.contains("plan-map-attribution-text")) return;
    const span = document.createElement("span");
    span.className = "plan-map-attribution-text";
    span.append(...text.childNodes);
    text.append(span);
    const note = document.createElement("small");
    note.className = "plan-map-travel-estimate";
    note.dataset.testid = "map-travel-note";
    note.textContent = t("map.travel_estimate");
    text.append(note);
  };
  wrapText();
  const observer = new MutationObserver(wrapText);
  observer.observe(text, { childList: true });
  const button = document.createElement("button");
  button.type = "button";
  button.className = "plan-map-attribution-toggle";
  button.textContent = "ⓘ";
  button.setAttribute("aria-controls", text.id);
  wrapper.append(button);
  let expanded = true;
  let automatic = true;
  const update = () => {
    text.hidden = !expanded;
    wrapper.classList.toggle("is-expanded", expanded);
    button.setAttribute("aria-label", label());
    button.setAttribute("aria-expanded", String(expanded));
  };
  const collapse = () => {
    if (!expanded) return;
    automatic = false;
    clearTimeout(timer);
    expanded = false;
    update();
  };
  const toggle = () => {
    automatic = false;
    clearTimeout(timer);
    expanded = !expanded;
    update();
  };
  button.onclick = toggle;
  // Native buttons provide Enter and Space activation, including assistive technology.
  const stop = (event: Event) => event.stopPropagation();
  for (const name of ["click", "dblclick", "pointerdown", "mousedown", "touchstart", "keydown", "wheel"]) {
    wrapper.addEventListener(name, stop);
  }
  const timer = setTimeout(() => {
    if (automatic && !wrapper.contains(document.activeElement)) collapse();
  }, 5000);
  // zoomstart also fires for fitBounds/flyTo. Listen to user input instead.
  const mapEvents = ["dragstart", "click"];
  const inputEvents = ["pointerdown", "wheel", "click", "keydown"];
  const container = map.getContainer();
  for (const name of mapEvents) map.on(name, collapse);
  // Capture sees zoom-control clicks even though Leaflet stops their propagation.
  for (const name of inputEvents) container.addEventListener(name, onInput, true);
  function onInput(event: Event) {
    if (event.target instanceof Node && wrapper.contains(event.target)) return;
    collapse();
  }
  document.addEventListener("pointerdown", onInput, true);
  document.addEventListener("click", onInput, true);
  update();
  return () => {
    document.removeEventListener("pointerdown", onInput, true);
    document.removeEventListener("click", onInput, true);
    observer.disconnect();
    clearTimeout(timer);
    for (const name of inputEvents) container.removeEventListener(name, onInput, true);
    for (const name of mapEvents) map.off(name, collapse);
    wrapper.remove();
  };
}
