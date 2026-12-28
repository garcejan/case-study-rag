import { LngLat, LngLatBounds, Map, Marker, NavigationControl, Popup } from "https://unpkg.com/maplibre-gl@6.23.1/dist/maplibre-gl.mjs";

import { dayName, hours, today } from "./shared.js";

const $ = id => document.getElementById(id);
const input = $("search");
const escape = text => String(text).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);
const plain = text => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();
const km = metres => (metres / 1000).toLocaleString("cs", { maximumFractionDigits: metres < 10000 ? 1 : 0 }) + " km";

const map = new Map({
  container: "map",
  style: "https://tiles.openfreemap.org/styles/liberty",
  bounds: [[12.0, 48.5], [18.9, 51.1]],
});
map.addControl(new NavigationControl({ showCompass: false }));

// --- Stores ---

let stores = [];
const placeMarker = new Marker({ color: "#d6204e" });

function todayHours(store) {
  const day = store.card.days.find(d => d.date === today());
  return day ? `Dnes ${hours(day)}` : "";
}

function popupHtml({ card }) {
  const { phone, email } = card;
  return [
    `<strong>${escape(card.name)}</strong><br>${escape(card.address)}`,
    `<dl>${card.days.map(day => `<dt>${escape(dayName(day.date))}</dt><dd>${hours(day)}</dd>`).join("")}</dl>`,
    card.days.some(day => day.source === "regular") && "<small>Běžná doba, o svátcích se může lišit</small>",
    phone && `<a href="tel:${escape(phone.replaceAll(" ", ""))}">${escape(phone)}</a>`,
    email && `<a href="mailto:${escape(email)}">${escape(email)}</a>`,
    `<a href="${escape(card.url)}" target="_blank" rel="noopener">Detail prodejny</a>`,
  ].filter(Boolean).join("");
}

const byDistance = point => stores
  .map(store => ({ store, metres: point.distanceTo(store.point) }))
  .sort((a, b) => a.metres - b.metres);

function showList(rows) {
  $("stores").replaceChildren(...rows.map(({ store, metres }) => {
    const li = document.createElement("li");
    li.innerHTML = `<button type="button"><span>${escape(store.card.name)}<small>${escape(store.card.address)}</small><small>${escape(todayHours(store))}</small></span>
  ${metres === undefined ? "" : `<b>${km(metres)}</b>`}</button>`;
    li.firstChild.onclick = () => openStore(store);
    return li;
  }));
  $("stores").scrollTop = 0;
}

function openStore(store) {
  for (const s of stores) if (s.marker.getPopup().isOpen()) s.marker.togglePopup();
  store.marker.togglePopup();
  map.flyTo({ center: store.point, zoom: 14 });
}

function openPlace(place) {
  const nearest = byDistance(place.point);
  for (const s of stores) if (s.marker.getPopup().isOpen()) s.marker.togglePopup();
  placeMarker.setLngLat(place.point).addTo(map);
  const bounds = new LngLatBounds(place.point, place.point);
  nearest.slice(0, 5).forEach(({ store }) => bounds.extend(store.point));
  map.fitBounds(bounds, { padding: 60, maxZoom: 14 });
  showList(nearest);
  $("status").textContent = `Nejblíže k: ${[place.name, place.area].filter(Boolean).join(", ")} (vzdušnou čarou)`;
}

function openTown(town, found) {
  const bounds = new LngLatBounds(found[0].point, found[0].point);
  for (const store of found) bounds.extend(store.point);
  map.fitBounds(bounds, { padding: 60, maxZoom: 14 });
  showList(found.map(store => ({ store })));
  $("status").textContent = `Prodejny, ${town}: ${found.length}`;
}

/** Links from the chat: ?store=666 opens a store, ?q=Praha shows the stores in a town. */
async function openLink() {
  const params = new URLSearchParams(location.search);
  const id = params.get("store"), query = params.get("q")?.trim();
  if (id) {
    const store = stores.find(s => s.card.id === id);
    if (store) openStore(store);
    else $("status").textContent = "Tuto prodejnu jsme nenašli. Tady jsou všechny.";
  } else if (query) {
    input.value = query;
    const found = stores.filter(s => plain(s.city) === plain(query));
    if (found.length) return openTown(found[0].city, found);
    await suggest(); // not a town with a store: search for the place
    if (options.length) pick(options[0]);
  }
}

// --- Search ---

let options = [], active = -1, shownFor = null, picked = null, request = 0, timer;

async function findPlaces(query) {
  const params = new URLSearchParams({ q: query, limit: 10, bbox: "12.0,48.5,18.9,51.1", lang: "default" });
  for (const layer of ["city", "district", "locality"]) params.append("layer", layer);
  const response = await fetch(`https://photon.komoot.io/api/?${params}`, { signal: AbortSignal.timeout(5000) });
  if (!response.ok) throw new Error(`Photon: ${response.status}`);
  const places = {};
  for (const { properties: p, geometry } of (await response.json()).features) {
    if (p.countrycode !== "CZ") continue;
    const area = [p.city !== p.name && p.city, p.county ?? p.state].filter(Boolean).join(", ");
    places[p.name + area] ??= { name: p.name, area, point: LngLat.convert(geometry.coordinates) };
  }
  return Object.values(places).slice(0, 5);
}

async function suggest() {
  const query = input.value.trim(), id = ++request;
  if (query.length < 2 || !stores.length) return hideSuggestions();
  let places = [], failed = false;
  try { places = await findPlaces(query); } catch (error) { console.warn(error); failed = true; }
  if (id !== request) return; // a newer search has started

  const words = plain(query).split(/[\s,]+/).filter(Boolean);
  const matches = stores.filter(s => words.every(w => s.text.includes(w))).slice(0, 5).map(store => ({
    name: `${store.card.name}, ${store.card.address}`, snippet: ["Prodejna", todayHours(store)].filter(Boolean).join(" · "), open: () => openStore(store),
  }));
  const placeOptions = places.map(place => {
    const { store, metres } = byDistance(place.point)[0];
    return { name: place.name, snippet: [place.area, `nejbližší prodejna ${km(metres)}, ${store.city}`].filter(Boolean).join(" · "), open: () => openPlace(place) };
  });
  // An exact place name first, then stores, then similar place names.
  const exact = o => plain(o.name) === plain(query);
  options = [...placeOptions.filter(exact), ...matches, ...placeOptions.filter(o => !exact(o))];
  shownFor = query;
  active = -1;

  $("suggestions").innerHTML = options.map((o, i) =>
    `<li id="option-${i}" role="option" aria-selected="false">${escape(o.name)}<small>${escape(o.snippet)}</small></li>`).join("")
    || `<li role="option" aria-disabled="true">${failed ? "Vyhledávání obcí teď nefunguje." : "Nic jsme nenašli."}</li>`;
  $("suggestions").hidden = false;
  input.setAttribute("aria-expanded", "true");
  input.removeAttribute("aria-activedescendant");
}

function hideSuggestions() {
  clearTimeout(timer);
  request++;
  options = [];
  shownFor = null;
  $("suggestions").hidden = true;
  input.setAttribute("aria-expanded", "false");
  input.removeAttribute("aria-activedescendant");
}

function pick(option) {
  input.value = picked = option.name;
  hideSuggestions();
  option.open();
}

input.oninput = () => {
  picked = null;
  clearTimeout(timer);
  timer = setTimeout(suggest, 250);
};
input.onblur = hideSuggestions;
input.onkeydown = event => {
  if (event.key === "Escape") hideSuggestions();
  if (!["ArrowDown", "ArrowUp"].includes(event.key) || !options.length) return;
  event.preventDefault();
  $(`option-${active}`)?.setAttribute("aria-selected", "false");
  active = event.key === "ArrowDown" ? (active + 1) % options.length : (active <= 0 ? options.length : active) - 1;
  const item = $(`option-${active}`);
  item.setAttribute("aria-selected", "true");
  item.scrollIntoView({ block: "nearest" });
  input.setAttribute("aria-activedescendant", item.id);
};
$("suggestions").onpointerdown = event => event.preventDefault(); // keep focus in the input
$("suggestions").onclick = event => {
  const item = event.target.closest("[id^=option-]");
  if (item) pick(options[item.id.slice(7)]);
};
$("form").onsubmit = async event => {
  event.preventDefault();
  if (input.value === picked) return;
  clearTimeout(timer);
  if (shownFor !== input.value.trim()) await suggest();
  if (shownFor === input.value.trim() && options.length) pick(options[Math.max(active, 0)]);
};

// --- Start ---

try {
  const response = await fetch("/stores.json");
  if (!response.ok) throw new Error(`Export: ${response.status}`);
  ({ stores } = await response.json());
  for (const store of stores) {
      store.point = new LngLat(store.longitude, store.latitude);
    store.text = plain(`${store.card.name} ${store.card.address}`);
    store.marker = new Marker({ color: "#0050ff", scale: 0.8 })
      .setLngLat(store.point)
      .setPopup(new Popup({ maxWidth: "300px" }).setHTML(popupHtml(store)))
      .addTo(map);
  }
  stores.sort((a, b) => a.city.localeCompare(b.city, "cs"));
  showList(stores.map(store => ({ store })));
  $("status").textContent = `Počet prodejen: ${stores.length}`;
  await openLink();
} catch (error) {
  console.error(error);
  $("status").textContent = "Prodejny se nepodařilo načíst. Zkuste stránku obnovit.";
}
