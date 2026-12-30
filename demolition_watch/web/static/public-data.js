/* Public snapshot filtering. No requests to a database or collection of visitor data. */
(function () {
  "use strict";
  const words = { STREET: "ST", AVENUE: "AVE", BOULEVARD: "BLVD", DRIVE: "DR", ROAD: "RD",
    COURT: "CRT", CRESCENT: "CRES", PLACE: "PL", TRAIL: "TRL", SQUARE: "SQ", WEST: "W", EAST: "E", NORTH: "N", SOUTH: "S" };
  function normalize(value) {
    return (value || "").toUpperCase().replace(/(\d)\s*[-–—]\s*(?=\d)/g, "$1-").replace(/(\d)\s*(?:1\/2|½)(?=\s|$)/g, "$1½").replace(/[.,]/g, " ").trim().split(/\s+/)
      .map(word => Object.hasOwn(words, word) ? words[word] : word).join(" ");
  }
  function matchers(query) {
    const term = normalize(query);
    if (!term) return { addressMatch: () => false, fileMatch: () => false };
    const compact = term.replaceAll(" ", "");
    const numbered = /^\d/.test(term);
    const addressMatch = value => {
      const address = normalize(value);
      if (!numbered) return address.includes(term);
      // Never return 125 for 25, or 25 East for a West query.
      return address === term || address.startsWith(term + " ") || address.startsWith(term + "-");
    };
    const fileMatch = value => /\d/.test(compact) && compact.length >= 5 &&
      normalize(value).replaceAll(" ", "").includes(compact);
    return { addressMatch, fileMatch };
  }
  function search(rows, query, decisions = []) {
    const { addressMatch, fileMatch } = matchers(query);
    const properties = rows.filter(row => addressMatch(row.display_address) || row.aliases?.some(addressMatch) ||
      row.applications.some(app => fileMatch(app.number)))
      .sort((a, b) => b.level - a.level || a.display_address.localeCompare(b.display_address));
    const records = decisions.filter(row => fileMatch(row.rh_file_number) ||
      row.addresses.some(addressMatch) || addressMatch(row.rental_address) ||
      row.project_addresses.some(addressMatch) || addressMatch(row.ibms_address))
      .map(row => ({ display_address: row.rental_address || row.rh_file_number, decision: row,
        projectOnly: !fileMatch(row.rh_file_number) && !row.addresses.some(addressMatch) && (Array.isArray(row.check?.allowed) || !addressMatch(row.rental_address)),
        applications: [], url: "/data#" + row.anchor, level: 3 }));
    return [...records, ...properties];
  }
  function mapFeatures(collection, level, year, status) {
    const features = [];
    const excludeEnded = status === "exclude-ended";
    const showApprovals = !year && (!status || excludeEnded);
    const ended = new Set(["Closed", "Withdrawn", "Refused", "Inactive", "Appeal Dismissed"]);
    for (const feature of collection.features) {
      const props = feature.properties;
      const matches = props.applications.filter(app =>
        (!year || String(app.year) === String(year)) && (excludeEnded ? !ended.has(app.status) : !status || app.status === status));
      // Approval-only addresses are included when no application filters are selected.
      if (!matches.length && !(props.approved && showApprovals)) continue;
      const strongest = Math.max(props.approved && showApprovals ? 3 : 1,
        ...matches.map(app => app.level));
      if (strongest >= Number(level)) features.push({ ...feature, properties: { ...props, level: strongest } });
    }
    return { type: "FeatureCollection", features };
  }
  function hearingMatch(query, addresses, file) {
    const { addressMatch, fileMatch } = matchers(query);
    return addresses.some(addressMatch) || file.split(",").some(fileMatch);
  }
  function localMinute(now) {
    const parts = new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/Toronto", year: "numeric", month: "2-digit", day: "2-digit",
      hourCycle: "h23", hour: "2-digit", minute: "2-digit"
    }).formatToParts(now);
    const t = Object.fromEntries(parts.map(part => [part.type, part.value]));
    return t.year + "-" + t.month + "-" + t.day + "T" + t.hour + ":" + t.minute;
  }
  window.DW_PUBLIC = { search, mapFeatures, hearingMatch, localMinute, normalize };
  const deadlines = document.querySelectorAll?.("[data-deadline]");
  if (deadlines?.length) {
    const minute = localMinute(new Date());
    for (const el of deadlines) {
      if (minute >= el.dataset.deadline) {
        el.textContent = "Listed speaking deadline has passed. Check the City notice for options.";
      }
    }
  }
  const banner = document.getElementById("release-status");
  if (banner && Date.now() - Date.parse(banner.dataset.asOf) > 36 * 3600000) {
    document.getElementById("freshness-warning").textContent =
      "Refresh is overdue. Check the City's application record for the latest information.";
  }
})();
