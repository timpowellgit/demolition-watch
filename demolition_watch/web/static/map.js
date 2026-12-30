/* Minimal MapLibre setup: one GeoJSON layer, one popup, one click target. */
(function initMap() {
  const container = document.getElementById("map");
  if (!container) return;

  const config = container.dataset;
  if (config.preview && !config.requested && "IntersectionObserver" in window) {
    const observer = new IntersectionObserver(entries => {
      if (!entries.some(entry => entry.isIntersecting)) return;
      observer.disconnect();
      config.requested = "true";
      initMap();
    });
    observer.observe(container);
    return;
  }
  const message = document.getElementById("map-status");
  function showError() {
    if (message) message.textContent = "Map unavailable. You can still search for an address.";
  }
  if (!window.maplibregl) {
    showError();
    return;
  }
  let publicData;
  let map;
  try {
    map = new maplibregl.Map({
      container: "map",
      style: "https://tiles.openfreemap.org/styles/positron",
      center: [-79.399, 43.685],
      ...(config.preview ? { bounds: [[-79.56, 43.58], [-79.247, 43.804]], fitBoundsOptions: { padding: 12 } } : {}),
      zoom: Number(config.zoom) || 11,
      scrollZoom: !config.preview,
      attributionControl: true,
    });
  } catch (error) {
    showError();
    return;
  }
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");

  const levelColor = ["match", ["get", "level"], 3, "#3045c9", 2, "#ae6017", "#52635b"];

  function sourceUrl() {
    const params = new URLSearchParams();
    params.set("level", document.getElementById("filter-level")?.value || config.level || "1");
    const year = document.getElementById("filter-year")?.value;
    const status = document.getElementById("filter-status")?.value;
    if (year) params.set("year", year);
    if (status) params.set("status", status);
    return (config.url || "/api/geojson") + "?" + params.toString();
  }

  const leads = document.getElementById("show-leads");
  async function data(includeAll = false) {
    if (!config.static) return sourceUrl();
    publicData ||= fetch(config.url).then(response => {
      if (!response.ok) throw new Error("Map data unavailable");
      return response.json();
    });
    if (includeAll) return publicData;
    if (config.files) {
      const all = await publicData;
      const ids = window.DW_VISIBLE_FILES;
      const features = all.features.filter(f => ids ? ids.has(f.properties.id) :
        (f.properties.meeting || (!f.properties.archive && f.properties.category !== "lead")));
      return {type: "FeatureCollection", features};
    }
    if (leads) config.level = leads.checked ? "2" : "3";
    return window.DW_PUBLIC.mapFeatures(await publicData,
      document.getElementById("filter-level")?.value || config.level || "1",
      document.getElementById("filter-year")?.value,
      document.getElementById("filter-status")?.value || (config.preview ? "exclude-ended" : ""));
  }
  function addHearingLabels(index) {
    const points = new Map(index.features.map(f => [f.properties.address, f.geometry.coordinates]));
    document.querySelectorAll(".docket .hearing").forEach(row => {
      // Use an explicit address only. The marker locates the notice, not all affected homes.
      const addresses = row.dataset.addresses.split("|");
      const location = addresses.map(value => points.get(window.DW_PUBLIC.normalize(value))).find(Boolean);
      if (!location) return;
      const link = row.querySelector("h3 a");
      const pin = document.createElement("a");
      pin.className = "notice-pin";
      pin.textContent = window.DW_PUBLIC.normalize(link.textContent).toLowerCase()
        .replace(/\b[a-z]/g, char => char.toUpperCase()).replace(" And ", " & ");
      pin.href = link.href;
      pin.title = row.innerText;
      pin.setAttribute("aria-label", "City hearing notice for " + link.textContent);
      const marker = new maplibregl.Marker({ element: pin, anchor: "bottom", offset: [0, -19] })
        .setLngLat(location).addTo(map);
      function fitLabel() {
        const width = container.clientWidth;
        const x = map.project(location).x;
        const inset = pin.offsetWidth / 2 + 6;
        const dx = x < 0 || x > width ? 0 : Math.max(inset - x, Math.min(0, width - inset - x));
        marker.setOffset([dx, -19]);
        pin.style.setProperty("--pointer", -dx + "px");
      }
      fitLabel();
      map.on("moveend", fitLabel);
      for (const target of [row, pin]) {
        for (const type of ["mouseenter", "mouseleave", "focusin", "focusout"]) {
          target.addEventListener(type, () => {
            const active = type === "mouseenter" || type === "focusin";
            row.classList.toggle("pointed", active);
            pin.classList.toggle("pointed", active);
          });
        }
      }
    });
  }
  map.on("error", () => { if (!map.getSource("properties")) showError(); });
  map.on("load", async function () {
    if (map.getLayer("water")) map.setPaintProperty("water", "fill-color", "#bdd8ef");
    let initial;
    try { initial = await data(); } catch (error) { showError(); return; }
    if (message) message.textContent = "";
    map.addSource("properties", { type: "geojson", data: initial });

    map.addLayer({
      id: "property-circles",
      type: "circle",
      source: "properties",
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 4, 14, 9],
        "circle-color": config.files ?
          ["case", ["any", ["get", "meeting"], ["==", ["get", "category"], "proposal"]], "#d34019",
            ["==", ["get", "category"], "approval"], "#243cba", "#52635b"] : levelColor,
        "circle-opacity": 0.77,
        "circle-stroke-width": 1,
        "circle-stroke-color": "#fbfaf7",
      },
    });

    if (config.static && config.preview) {
      const points = await data(true);
      if (config.files) {
        const notices = points.features.filter(f => f.properties.meeting);
        addHearingLabels({features: notices});
      } else addHearingLabels(points);
    }
    if (config.files && !config.preview) refresh();
    const popup = new maplibregl.Popup({ closeButton: true, maxWidth: "280px" });
    document.addEventListener("files-filtered", () => popup.remove());
    map.on("click", "property-circles", function (event) {
      const feature = event.features[0];
      const props = feature.properties;
      const label = { 1: "Application detected", 2: "Possible rental displacement", 3: "Documented record" };
      const content = document.createElement("div");
      const address = document.createElement("strong");
      address.textContent = props.address;
      const evidence = document.createElement("p");
      evidence.textContent = props.label || (label[props.level] || "") + (Number(props.level) === 2 ? " — unverified" : "");
      const link = document.createElement("a");
      link.href = props.url;
      link.textContent = config.files ? "Open building file" : "Open property";
      const [longitude, latitude] = feature.geometry.coordinates;
      const streetView = document.createElement("a");
      const panorama = new URL("https://www.google.com/maps/@");
      panorama.search = new URLSearchParams({ api: "1", map_action: "pano", viewpoint: `${latitude},${longitude}` });
      streetView.href = panorama.href;
      streetView.target = "_blank";
      streetView.rel = "noopener noreferrer";
      streetView.textContent = "Street View";
      const actions = document.createElement("div");
      actions.className = "map-popup-actions";
      actions.append(link, streetView);
      const location = document.createElement("small");
      location.textContent = props.municipalAddressId
        ? "City address point " + props.municipalAddressId + " · " + props.pointType
        : "Approximate planning location";
      content.append(address, location, evidence, actions);
      popup.setLngLat(feature.geometry.coordinates).setDOMContent(content).addTo(map);
    });
    map.on("mouseenter", "property-circles", function () {
      map.getCanvas().style.cursor = "pointer";
    });
    map.on("mouseleave", "property-circles", function () {
      map.getCanvas().style.cursor = "";
    });
  });

  document.addEventListener("files-filtered", refresh);
  let refreshNumber = 0;
  async function refresh() {
    const number = ++refreshNumber;
    const source = map.getSource("properties");
    if (source) {
      try {
        const selected = await data();
        if (number === refreshNumber) source.setData(selected);
      } catch (error) { showError(); }
    }
  }
  ["filter-level", "filter-year", "filter-status", "show-leads"].forEach(function (id) {
    document.getElementById(id)?.addEventListener("change", refresh);
  });
})();
