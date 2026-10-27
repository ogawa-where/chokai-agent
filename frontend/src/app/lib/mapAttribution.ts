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
  text.id = `plan-map-attribution-${++attributionId}`;
  const wrapText = () => {
    if (text.firstElementChild?.classList.contains("plan-map-attribution-text")) return;
    const span = document.createElement("span");
    span.className = "plan-map-attribution-text";
    span.append(...text.childNodes);
    text.append(span);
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
    if (!automatic || wrapper.contains(document.activeElement)) return;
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
  const timer = setTimeout(collapse, 5000);
  // dragstart is user initiated; movestart would also hide on initial fitBounds.
  const listen = () => {
    for (const name of ["dragstart", "zoomstart", "click"]) map.on(name, collapse);
  };
  map.whenReady(listen);
  map.getContainer().addEventListener("pointerdown", collapse);
  update();
  return () => {
    observer.disconnect();
    clearTimeout(timer);
    map.off("load", listen);
    map.getContainer().removeEventListener("pointerdown", collapse);
    for (const name of ["dragstart", "zoomstart", "click"]) map.off(name, collapse);
    wrapper.remove();
  };
}
