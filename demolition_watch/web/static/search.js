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
    status.textContent = `${results.length} matching addresses. ` +
      (results.length > 100 ? "Showing the first 100. " : "") +
      (results.length ? "" : "Try a street name. No match does not establish that a property is unaffected.");
    const labels = { 1: "Application detected", 2: "Possible displacement — unverified", 3: "Documented proposal / approval" };
    for (const row of results.slice(0, 100)) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      link.className = "address";
      link.href = row.url;
      link.textContent = row.display_address;
      const info = document.createElement("p");
      info.className = "small";
      info.textContent = `${labels[row.level]} · ${row.applications.length} applications` +
        (row.ward_name ? ` · ${row.ward_name}` : "");
      item.append(link, info);
      list.append(item);
    }
    list.hidden = !results.length;
  } catch (error) {
    status.textContent = "Search could not load. Please try again; this is not a no-match result.";
  }
})();
