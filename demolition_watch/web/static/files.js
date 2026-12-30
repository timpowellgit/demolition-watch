(() => {
  "use strict";
  document.getElementById("print-page")?.addEventListener("click", () => window.print());
  const group = document.getElementById("filter-type");
  if (!group) return;
  const input = document.getElementById("filter-text");
  const count = document.getElementById("file-count");
  const note = document.getElementById("filter-note");
  const { normalize } = window.DW_PUBLIC;
  const params = new URLSearchParams(location.search);
  const rows = Array.from(document.querySelectorAll("#file-list [data-id]"), el => ({
    el, groups: el.dataset.groups.split(/\s+/),
    addresses: el.hasAttribute("data-addresses") ? [el.dataset.id, ...el.dataset.addresses.split("|")].map(normalize) : null,
    keys: [el.querySelector("h3").textContent, el.dataset.id, ...el.dataset.query.split("|")].map(normalize)
  }));
  input.value = params.get("q") || "";
  const initial = group.value;
  if ([...group.options].some(o => o.value === params.get("group"))) group.value = params.get("group");
  function update() {
    const q = normalize(input.value);
    const ids = new Set();
    const term = q.replaceAll(" ", "");
    const addressSearch = /^\d/.test(q) && params.get("org") !== "1";
    for (const {el, groups, keys: all, addresses} of rows) {
      const keys = addressSearch && addresses ? addresses : all;
      const found = !q || keys.some(k => {
        if (!addressSearch) return k.includes(q);
        if (term.length >= 5 && k.replaceAll(" ", "").startsWith(term)) return true;
        return k === q || k.startsWith(q + " ") || k.startsWith(q + "-") || k.startsWith(q + "–");
      });
      el.hidden = !found || !groups.includes(group.value);
      if (!el.hidden) ids.add(el.dataset.id);
    }
    window.DW_VISIBLE_FILES = ids;
    document.dispatchEvent(new Event("files-filtered"));
    count.textContent = ids.size + (ids.size === 1 ? " record" : " records") +
      (!ids.size ? " · Try a street name or a wider group." : "");
    if (note) note.hidden = group.value !== "recent";
    const url = new URL(location.href);
    if (!params.has("org")) url.searchParams.delete("org");
    if (input.value) url.searchParams.set("q", input.value); else url.searchParams.delete("q");
    if (group.value !== initial) url.searchParams.set("group", group.value); else url.searchParams.delete("group");
    history.replaceState(null, "", url);
  }
  group.addEventListener("change", update);
  input.addEventListener("input", () => {
    params.delete("org");
    if (input.value && group.value === "recent") group.value = "all";
    update();
  });
  update();
})();
