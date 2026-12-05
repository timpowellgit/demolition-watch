(async function () {
  "use strict";
  const input = document.getElementById("q");
  const status = document.getElementById("search-status");
  const list = document.getElementById("search-results");
  const query = new URLSearchParams(window.location.search).get("q") || "";
  input.value = query;
  if (!query.trim()) return;
  status.textContent = "Searching published addresses…";
  try {
    const response = await fetch("/public/search.json");
    if (!response.ok) throw new Error("Search index unavailable");
    const results = window.DW_PUBLIC.search(await response.json(), query);
    status.textContent = `${results.length} matching ${results.length === 1 ? "address" : "addresses"}. ` +
      (results.length > 100 ? "Showing the first 100. " : "") +
      (results.length ? "" : "Try a street name. No match does not establish that a property is unaffected.");
    const labels = { 1: "Application detected", 2: "Possible displacement · Unverified", 3: "Documented record" };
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
      info.textContent = [row.ward_name, `${count} ${count === 1 ? "application" : "applications"}`]
        .filter(Boolean).join(" · ");
      const evidence = document.createElement("span");
      evidence.className = `badge l${row.level}`;
      evidence.textContent = labels[row.level];
      details.append(link, info);
      item.append(details, evidence);
      list.append(item);
    }
    list.hidden = !results.length;
  } catch (error) {
    status.textContent = "Search could not load. Please try again; this is not a no-match result.";
  }
})();
