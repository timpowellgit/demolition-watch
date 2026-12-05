/* Minimal MapLibre setup: one GeoJSON layer, one popup, one click target. */
(function () {
  const container = document.getElementById("map");
  if (!container || !window.maplibregl) return;

  const config = container.dataset;
  let publicData;
  const map = new maplibregl.Map({
    container: "map",
    style: "https://tiles.openfreemap.org/styles/liberty",
    center: [-79.39, 43.66],
    zoom: Number(config.zoom) || 11,
    attributionControl: true,
  });
  map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");

  const levelColor = ["match", ["get", "level"], 3, "#7f1d1d", 2, "#9a5b00", "#5b6673"];

  function sourceUrl() {
    const params = new URLSearchParams();
    params.set("level", document.getElementById("filter-level")?.value || config.level || "1");
    const year = document.getElementById("filter-year")?.value;
    const status = document.getElementById("filter-status")?.value;
    if (year) params.set("year", year);
    if (status) params.set("status", status);
    return (config.url || "/api/geojson") + "?" + params.toString();
  }

  async function data() {
    if (!config.static) return sourceUrl();
    publicData ||= fetch(config.url).then(response => {
      if (!response.ok) throw new Error("Map data unavailable");
      return response.json();
    });
    return window.DW_PUBLIC.mapFeatures(await publicData,
      document.getElementById("filter-level")?.value || config.level || "1",
      document.getElementById("filter-year")?.value,
      document.getElementById("filter-status")?.value);
  }
  function showError() {
    const message = document.getElementById("map-status");
    if (message) message.textContent = "Map data could not load. Please use address search.";
  }
  map.on("load", async function () {
    let initial;
    try { initial = await data(); } catch (error) { showError(); return; }
    map.addSource("properties", { type: "geojson", data: initial });

    map.addLayer({
      id: "property-circles",
      type: "circle",
      source: "properties",
      paint: {
        "circle-radius": ["interpolate", ["linear"], ["zoom"], 10, 3.5, 14, 9],
        "circle-color": levelColor,
        "circle-opacity": 0.82,
        "circle-stroke-width": 1,
        "circle-stroke-color": "#fbfaf7",
      },
    });

    const popup = new maplibregl.Popup({ closeButton: true, maxWidth: "280px" });
    map.on("click", "property-circles", function (event) {
      const feature = event.features[0];
      const props = feature.properties;
      const label = { 1: "Application detected", 2: "Possible rental displacement", 3: "Documented proposal" };
      const content = document.createElement("div");
      const address = document.createElement("strong");
      address.textContent = props.address;
      const evidence = document.createElement("p");
      evidence.textContent = (label[props.level] || "") + (Number(props.level) === 2 ? " — unverified" : "");
      const link = document.createElement("a");
      link.href = props.url;
      link.textContent = "Open property";
      content.append(address, evidence, link);
      popup.setLngLat(feature.geometry.coordinates).setDOMContent(content).addTo(map);
    });
    map.on("mouseenter", "property-circles", function () {
      map.getCanvas().style.cursor = "pointer";
    });
    map.on("mouseleave", "property-circles", function () {
      map.getCanvas().style.cursor = "";
    });
  });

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
  ["filter-level", "filter-year", "filter-status"].forEach(function (id) {
    document.getElementById(id)?.addEventListener("change", refresh);
  });
})();
