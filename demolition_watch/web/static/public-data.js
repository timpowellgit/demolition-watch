/* Public snapshot filtering. No requests to a database or collection of visitor data. */
(function () {
  "use strict";
  function search(rows, query) {
    const term = query.trim().toLowerCase();
    if (!term) return [];
    return rows.filter(row => row.display_address.toLowerCase().includes(term) ||
      row.applications.some(app => (app.number || "").toLowerCase().includes(term)))
      .sort((a, b) => b.level - a.level || a.display_address.localeCompare(b.display_address));
  }
  function mapFeatures(collection, level, year, status) {
    const features = [];
    for (const feature of collection.features) {
      const props = feature.properties;
      const matches = props.applications.filter(app =>
        (!year || String(app.year) === String(year)) && (!status || app.status === status));
      // Approval-only addresses are included when no application filters are selected.
      if (!matches.length && !(props.approved && !year && !status)) continue;
      const strongest = Math.max(props.approved && !year && !status ? 3 : 1,
        ...matches.map(app => app.level));
      if (strongest >= Number(level)) features.push({ ...feature, properties: { ...props, level: strongest } });
    }
    return { type: "FeatureCollection", features };
  }
  window.DW_PUBLIC = { search, mapFeatures };
  const banner = document.getElementById("release-status");
  if (banner && Date.now() - Date.parse(banner.dataset.asOf) > 36 * 3600000) {
    document.getElementById("freshness-warning").textContent =
      "Refresh is overdue. Check the City's application record for the latest information.";
  }
})();
