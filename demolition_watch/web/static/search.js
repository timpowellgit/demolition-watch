(async function () {
  "use strict";
  const input = document.getElementById("q");
  const status = document.getElementById("search-status");
  const list = document.getElementById("search-results");
  const query = new URLSearchParams(window.location.search).get("q") || "";
  input.value = query;
  if (!query.trim()) return;
  // Render Clerk notices independently, even if the property index fails to load.
  const hearings = document.getElementById("matching-hearings");
  for (const el of hearings.querySelectorAll(".hearing")) {
    el.hidden = !window.DW_PUBLIC.hearingMatch(query, el.dataset.addresses.split("|"), el.dataset.file);
    if (!el.hidden) hearings.hidden = false;
  }
  status.textContent = "Searching published addresses…";
  try {
    const response = await fetch("/public/search.json");
    if (!response.ok) throw new Error("Search index unavailable");
    let decisions = [];
    let warning = "";
    try {
      const register = await fetch("/public/decisions.json");
      if (!register.ok) throw new Error("Register unavailable");
      decisions = await register.json();
    } catch {
      warning = "Council decisions could not load. Showing property results only. ";
    }
    const results = window.DW_PUBLIC.search(await response.json(), query, decisions);
    if (list.dataset.profiles) {
      try {
        const profiles = await fetch("/public/buildings.json");
        if (!profiles.ok) throw new Error();
        const { hearingMatch, normalize } = window.DW_PUBLIC;
        const matches = (await profiles.json()).filter(r =>
          hearingMatch(query, r.restricted ? r.aliases : [...r.aliases, r.display_address], [r.file, r.plan].join(",")) ||
          (!/^\d/.test(query.trim()) && r.companies.some(name => normalize(name).includes(normalize(query)))));
        matches.sort((a, b) => Number(a.category === "history") - Number(b.category === "history"));
        results.unshift(...matches.map(r => ({...r, profile: true, applications: []})));
      } catch {
        warning += "Building profiles could not load. ";
      }
    }
    status.textContent = warning + (hearings.hidden ? "" : "Property and decision records below. ") + `${results.length} matching ${results.length === 1 ? "record" : "records"}. ` +
      (results.length > 100 ? "Showing the first 100. " : "") +
      (results.length ? "" : "Try a street name. No match does not establish that a property is unaffected.");
    const labels = { 0: "Address on file", 1: "Application detected", 2: "Possible displacement · Unverified", 3: "Documented record" };
    for (const row of results.slice(0, 100)) {
      const item = document.createElement("li");
      const details = document.createElement("div");
      const link = document.createElement("a");
      link.className = "record-address";
      link.href = row.url;
      link.textContent = row.display_address;
      const info = document.createElement("p");
      info.className = "record-meta";
      const count = row.applications.length;
      info.textContent = row.profile ? [row.status, row.file, row.date, row.scope_note].filter(Boolean).join(" · ") : row.decision
        ? [row.decision.check?.allowed ? "Address scope disputed. Check the decision before linking this building." : "",
           row.decision.check?.conflict ? "Source discrepancy. Check the source." : "",
           row.projectOnly ? "Project address match only. Check the rental addresses above." : "",
           row.decision.rh_file_number, row.decision.approval_date, row.decision.approval_type].filter(Boolean).join(" · ")
        : [row.ward_name, `${count} ${count === 1 ? "application" : "applications"}`]
        .filter(Boolean).join(" · ");
      if (!row.decision && count) {
        const statuses = [...new Set(row.applications.map(app => app.status).filter(Boolean))];
        if (statuses.length) info.textContent += " · " + statuses.join(", ");
      }
      const evidence = document.createElement("span");
      evidence.className = row.profile || row.projectOnly ? "badge" : `badge l${row.level}`;
      const archived = count && row.applications.every(app =>
        ["Closed", "Inactive", "Withdrawn", "Refused", "Appeal Dismissed"].includes(app.status));
      evidence.textContent = row.profile ? "Building file" : row.projectOnly ? "Wider site only" : row.decision ? "Council decision" :
        (archived && row.level < 3 ? "Historical · " : "") + labels[row.level];
      details.append(link, info);
      item.append(details, evidence);
      list.append(item);
    }
    list.hidden = !results.length;
  } catch (error) {
    status.textContent = "Search could not load. Please try again; this is not a no-match result.";
  }
})();
