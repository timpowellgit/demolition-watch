/* Minimal MapLibre setup: one GeoJSON layer, one popup, one click target. */
(function () {
  const container = document.getElementById("map");
  if (!container || !window.maplibregl) return;

  const config = window.DW_MAP || {};
  const map = new maplibregl.Map({
    container: "map",
    style: "https://tiles.openfreemap.org/styles/liberty",
    center: [-79.39, 43.66],
    zoom: config.zoom || 11,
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

  map.on("load", function () {
    map.addSource("properties", { type: "geojson", data: sourceUrl() });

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
      popup
        .setLngLat(feature.geometry.coordinates)
        .setHTML(
          '<strong>' + props.address + "</strong><br>" +
          '<span style="font-size:12px">' + (label[props.level] || "") + "</span><br>" +
          '<a href="' + props.url + '">Open property</a>'
        )
        .addTo(map);
    });
    map.on("mouseenter", "property-circles", function () {
      map.getCanvas().style.cursor = "pointer";
    });
    map.on("mouseleave", "property-circles", function () {
      map.getCanvas().style.cursor = "";
    });
  });

  function refresh() {
    const source = map.getSource("properties");
    if (source) source.setData(sourceUrl());
  }
  ["filter-level", "filter-year", "filter-status"].forEach(function (id) {
    document.getElementById(id)?.addEventListener("change", refresh);
  });
})();
