(function () {
  "use strict";
  const tracker = document.getElementById("salvage-tracker");
  if (!tracker) return;

  const filters = document.getElementById("salvage-filters");
  const query = document.getElementById("salvage-query");
  const days = document.getElementById("salvage-days");
  const work = document.getElementById("salvage-work");
  const stage = document.getElementById("salvage-stage");
  const masonry = document.getElementById("salvage-masonry");
  const city = document.getElementById("salvage-city");
  const heritage = document.getElementById("salvage-heritage");
  const contactFilter = document.getElementById("salvage-contact");
  const savedOnly = document.getElementById("salvage-saved");
  const empty = document.getElementById("salvage-empty");
  const count = document.getElementById("salvage-count");
  const mapElement = document.getElementById("salvage-map");
  const svDialog = document.getElementById("streetview-dialog");
  const svFrame = document.getElementById("streetview-frame");
  const svExternal = document.getElementById("streetview-external");
  const mapMessage = document.getElementById("salvage-map-message");
  const today = Date.parse(tracker.dataset.today);
  const storageKey = "demolition-watch-salvage-saved-v1";
  const records = new Map();
  let saved = new Set();
  let map;
  let popup;
  let visible = [];

  try {
    const stored = JSON.parse(localStorage.getItem(storageKey) || "[]");
    if (Array.isArray(stored)) saved = new Set(stored.filter(id => typeof id === "string"));
  } catch (_) {
    // Saving still works for this visit when browser storage is unavailable.
  }

  for (const element of document.querySelectorAll(".salvage-record")) {
    const details = element.dataset;
    const heading = element.querySelector(".lead-address");
    const streetView = element.querySelector(".street-view");
    const save = element.querySelector("[data-save]");
    const locate = element.querySelector("[data-locate]");
    const id = details.id;
    const coordinates = streetView ? [Number(details.lng), Number(details.lat)] : null;
    const record = {
      id, element, heading, streetView, locate, coordinates,
      text: element.textContent.toLowerCase().replace(/\s+/g, " "),
      age: (today - Date.parse(details.activity)) / 86400000,
      stage: details.stage, work: details.work, city: details.city || "",
      heritage: (details.heritage || "").split("|").filter(Boolean),
      masonry: details.masonry === "true",
      hasContact: details.hasContact === "true",
      roles: (details.contactRoles || "").split("|").filter(Boolean),
      types: (details.contactTypes || "").split("|").filter(Boolean),
      permitBuilder: details.permitBuilder === "true",
    };
    records.set(id, record);
    function updateSaveButton() {
      save.setAttribute("aria-pressed", String(saved.has(id)));
      save.textContent = saved.has(id) ? "Saved" : "Save";
      save.setAttribute("aria-label", (saved.has(id) ? "Remove saved lead for " : "Save lead for ") + heading.textContent);
    }
    updateSaveButton();
    save.hidden = false;
    save.addEventListener("click", () => {
      if (saved.has(id)) saved.delete(id);
      else saved.add(id);
      try { localStorage.setItem(storageKey, JSON.stringify([...saved])); } catch (_) {}
      updateSaveButton();
      applyFilters();
      if (element.hidden) savedOnly.focus();
    });
    locate?.addEventListener("click", () => {
      mapElement.focus();
      map.jumpTo({ center: coordinates, zoom: Math.max(map.getZoom(), 15) });
      showPopup([record], coordinates);
    });
  }

  function features() {
    return {
      type: "FeatureCollection",
      features: visible.filter(record => record.coordinates).map(record => ({
        type: "Feature",
        geometry: { type: "Point", coordinates: record.coordinates },
        properties: { id: record.id, stage: record.stage },
      })),
    };
  }

  function contactMatches(record, mode) {
    if (mode === "any") return true;
    if (mode === "has") return record.hasContact;
    if (mode === "none") return !record.hasContact && !record.permitBuilder;
    if (mode === "numbered") return record.types.includes("numbered");
    if (mode === "builder") return !record.hasContact && record.permitBuilder;
    if (mode === "demolition") {
      return record.roles.some(role => role.includes("demolition contractor"));
    }
    if (mode === "prime") return record.roles.includes("awarded prime contractor for demolition");
    if (mode === "office") {
      return record.roles.some(role =>
        role.includes("developer") || role.includes("applicant") || role.includes("office"));
    }
    return true;
  }

  function heritageMatches(record, mode) {
    if (mode === "any") return true;
    const statuses = record.heritage.map(value => value.toLowerCase());
    if (mode === "none") return statuses.length === 0;
    if (mode === "register") return statuses.length > 0;
    if (mode === "part_iv") return statuses.some(value => value.startsWith("part iv"));
    if (mode === "part_v") return statuses.some(value => value.startsWith("part v") && !value.startsWith("part vi"));
    if (mode === "listed") return statuses.includes("listed");
    return true;
  }

  function applyFilters() {
    const words = query.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
    visible = [];
    for (const record of records.values()) {
      const matches = record.age < Number(days.value)
        && (!work.value || record.work === work.value)
        && (stage.value === "active" ? record.stage !== "cleared" : record.stage === stage.value)
        && (!masonry.checked || record.masonry)
        && (!city?.value || record.city === city.value)
        && heritageMatches(record, heritage?.value || "any")
        && contactMatches(record, contactFilter.value)
        && (!savedOnly.checked || saved.has(record.id))
        && words.every(word => record.text.includes(word));
      record.element.hidden = !matches;
      if (matches) visible.push(record);
    }
    const mapped = visible.filter(record => record.coordinates).length;
    count.textContent = `${visible.length} matching ${visible.length === 1 ? "permit" : "permits"} · ${mapped} on the map`;
    empty.hidden = visible.length > 0;
    popup?.remove();
    map?.getSource("salvage-leads")?.setData(features());
  }

  function showPopup(matches, coordinates) {
    const content = document.createElement("div");
    for (const record of matches) {
      const address = document.createElement("strong");
      address.textContent = record.heading.textContent;
      const actions = document.createElement("div");
      actions.className = "map-popup-actions";
      const details = document.createElement("a");
      details.href = "#" + record.element.id;
      details.textContent = "Permit details";
      details.addEventListener("click", () => {
        popup.remove();
        record.heading.focus();
      });
      actions.append(details, record.streetView.cloneNode(true));
      content.append(address, actions);
    }
    popup.setLngLat(coordinates).setDOMContent(content).addTo(map);
  }

  function openStreetView(link) {
    const mapsKey = svDialog?.dataset.mapsKey;
    if (!mapsKey || !svFrame) return false;
    const [lat, lng] = (link.dataset.streetview || "").split(",");
    if (!lat || !lng) return false;
    svFrame.src = "https://www.google.com/maps/embed/v1/streetview?key=" +
      encodeURIComponent(mapsKey) +
      "&location=" + encodeURIComponent(lat + "," + lng) +
      "&heading=0&pitch=0&fov=80";
    if (svExternal) svExternal.href = link.href;
    svDialog.showModal();
    return true;
  }

  document.addEventListener("click", event => {
    const link = event.target.closest("[data-streetview]");
    if (link && openStreetView(link)) event.preventDefault();
    if (event.target.closest("[data-streetview-close]")) svDialog?.close();
  });
  svDialog?.addEventListener("close", () => { if (svFrame) svFrame.src = "about:blank"; });

  filters.hidden = false;
  filters.addEventListener("change", applyFilters);
  query.addEventListener("input", applyFilters);
  if (Date.now() - Date.parse(tracker.dataset.asOf) > 36 * 3600000) {
    document.getElementById("salvage-stale").textContent =
      " Refresh is overdue. Check the City permit lookup for the latest status.";
  }
  const linkedLead = records.get(window.location.hash.slice("#lead-".length));
  if (linkedLead?.age >= Number(days.value)) days.value = "365";
  if (linkedLead?.stage === "cleared") stage.value = "cleared";
  applyFilters();

  function mapUnavailable() {
    mapMessage.textContent = "Map unavailable. Permit details and Street View links are available in the list.";
  }

  try {
    map = new window.maplibregl.Map({
      container: mapElement,
      style: "https://tiles.openfreemap.org/styles/liberty",
      center: [-79.39, 43.70], zoom: 10.2, scrollZoom: false,
    });
  } catch (_) {
    mapUnavailable();
    return;
  }
  map.addControl(new window.maplibregl.NavigationControl({ showCompass: false }));
  map.on("error", () => {
    if (!map.getSource("salvage-leads")) mapUnavailable();
  });
  map.on("load", () => {
    mapMessage.textContent = "";
    map.addSource("salvage-leads", { type: "geojson", data: features() });
    map.addLayer({
      id: "salvage-pins", type: "circle", source: "salvage-leads",
      paint: {
        "circle-color": ["match", ["get", "stage"], "issued", "#2e5c47", "inspection", "#85383d", "cleared", "#52635b", "#a45322"],
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 5, 16, 10],
        "circle-stroke-color": "#fffef8", "circle-stroke-width": 1,
      },
    });
    popup = new window.maplibregl.Popup({ maxWidth: "270px" });
    map.on("click", "salvage-pins", event => {
      const first = records.get(event.features[0].properties.id);
      const [longitude, latitude] = first.coordinates;
      const matches = visible.filter(record =>
        record.coordinates?.[0] === longitude && record.coordinates[1] === latitude);
      showPopup(matches, first.coordinates);
    });
    map.on("mouseenter", "salvage-pins", () => { map.getCanvas().style.cursor = "pointer"; });
    map.on("mouseleave", "salvage-pins", () => { map.getCanvas().style.cursor = ""; });
    for (const record of records.values()) {
      if (record.locate) record.locate.hidden = false;
    }
  });
})();
