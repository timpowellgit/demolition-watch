/* Only public decision identifiers go in the URL. Cost inputs never leave this page. */
(function () {
  "use strict";

  function pairFor(files, first, second) {
    const lookup = id => files.find(f => f.id === (id || "").toUpperCase());
    const firstMatch = lookup(first);
    const secondMatch = lookup(second);
    // Never silently substitute another decision for a missing link.
    const a = first ? firstMatch : files.find(f => f !== secondMatch);
    const b = second ? secondMatch : files.find(f => f !== a);
    return [a || null, b && b !== a ? b : null];
  }

  function splitEvidence(file) {
    const council = [], staff = [];
    for (const document of file.terms) {
      if (document.stage === "Council" || document.stage === "Amendment") council.push(document);
      if (document.stage === "Staff") staff.push(document);
    }
    for (const report of file.assistance || []) {
      if (report.stage === "Staff recommendation") staff.push(report);
    }
    return { council, staff };
  }

  // Work in integer cents. Reject incomplete, negative and imprecise entries.
  function calculate(current, temporary, duration, moves = "", offer = "") {
    const amounts = [current, temporary, moves || "0", offer || "0"];
    if (!/^\d+$/.test(duration) || Number(duration) < 1 || Number(duration) > 600 ||
        amounts.some(s => !/^(?:\d+|\d*\.\d{1,2})$/.test(s))) return null;
    const [rent, away, moving, assistance] = amounts.map(s => Math.round(Number(s) * 100));
    const monthly = Math.max(0, away - rent);
    const stay = monthly * Number(duration);
    const gross = stay + moving;
    if (![rent, away, moving, assistance, gross].every(Number.isSafeInteger)) return null;
    return { monthly, stay, gross, total: Math.max(0, gross - assistance) };
  }

  if (typeof module !== "undefined") {
    module.exports = { pairFor, splitEvidence, calculate };
    return;
  }
  const get = id => document.getElementById(id);
  const element = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (className) node.className = className;
    return node;
  };
  const link = (label, url) => {
    const node = element("a", label);
    node.href = url;
    return node;
  };
  const topics = JSON.parse(get("compare").dataset.topics);
  const money = new Intl.NumberFormat("en-CA", { style: "currency", currency: "CAD" });
  const inputs = ["rent-now", "rent-away", "months-away", "moving", "assistance"].map(get);
  const example = get("rent-example");
  function updateCosts() {
    const values = inputs.map(i => i.value);
    const result = inputs.every(i => i.validity.valid) && calculate(...values);
    const pending = inputs.slice(0, 3).some(i => !i.value && !i.validity.badInput);
    for (const [id, field] of [["monthly-gap","monthly"], ["stay-gap","stay"], ["cost-gross","gross"]]) {
      get(id).textContent = result ? money.format(result[field] / 100) : "—";
    }
    const total = get("cost-total");
    total.classList.toggle("calculated", !!result);
    total.textContent = result ? money.format(result.total / 100) : pending ?
      "Enter both rents and the number of months." :
      "Use non-negative dollar amounts with up to two decimal places and 1–600 whole months.";
  }
  function clearCosts() {
    for (const input of inputs) input.value = "";
    example.value = "";
    updateCosts();
  }
  for (const input of inputs) input.addEventListener("input", () => {
    if (input === inputs[1]) example.value = "";
    updateCosts();
  });
  example.addEventListener("change", () => {
    inputs[1].value = example.value;
    updateCosts();
  });
  get("clear-cost").addEventListener("click", () => { clearCosts(); inputs[0].focus(); });
  window.addEventListener("pagehide", clearCosts);
  clearCosts();

  function citation(doc) {
    const source = element("small", null, "compare-source");
    const label = doc.locator || doc.version;
    const name = (doc.stage === "Council" || doc.stage === "Amendment") ? doc.version + " · " + label : label;
    source.append(link(name, doc.url));
    if (doc.council && doc.clause) source.append(" · ", link(doc.clause, doc.council));
    source.append(" · checked " + doc.checked.slice(0, 10));
    return source;
  }
  function column(i, site) {
    const cell = element("div", null, "compare-cell");
    const letter = element("span", i === 0 ? "A" : "B", "compare-letter");
    letter.setAttribute("aria-hidden", "true");
    cell.append(letter, element("span", (i === 0 ? "Decision A" : "Decision B") + (site ? ", " + site : ""), "sr-only"));
    return cell;
  }
  function row(parent, label, entries, pair) {
    if (entries.every(items => !items.length)) return;
    const group = element("div", null, "compare-row");
    const columns = element("div", null, "pair");
    group.append(element("h3", label), columns);
    entries.forEach((items, i) => {
      const cell = column(i, pair[i].site);
      if (!items.length) cell.append(element("p", "No indexed term", "qualification"));
      for (const [doc, value] of items) {
        if (doc.stage === "Amendment") cell.append(element("strong", "Amendment"));
        cell.append(element("p", value), citation(doc));
      }
      columns.append(cell);
    });
    parent.append(group);
  }

  function render(pair) {
    const summary = get("compare-summary"), conditions = get("compare-terms"), staff = get("compare-staff");
    for (const node of [summary, conditions, staff]) node.replaceChildren();
    const evidence = pair.map(splitEvidence);
    pair.forEach((file, i) => {
      const cell = column(i);
      const heading = element("h3");
      heading.append(link(file.site, file.url));
      cell.append(heading, element("small", file.id + " · " + (file.date || "Date unknown")),
        element("p", (file.existing ?? "Unknown") + " approved for removal · " +
          (file.replacements ?? "Unknown") + " required replacements"));
      summary.append(cell);
    });
    for (const [field, label] of topics) {
      row(conditions, label, evidence.map(e => e.council.filter(d => d.terms[field]).map(d => [d, d.terms[field]])), pair);
    }
    const bedrooms = get("compare-bedrooms");
    bedrooms.replaceChildren();
    row(bedrooms, "Bedrooms · existing → replacement", pair.map(f => {
      const mix = f.bedrooms?.mix;
      if (!mix) return [];
      const text = ["Studios", "1 bedroom", "2 bedrooms", "3 bedrooms", "4 bedrooms", "5 bedrooms"]
        .filter(type => mix[type]).map(type => type + " " + mix[type]).join(" · ");
      return [[f.bedrooms, text]];
    }), pair);
    const categories = new Set(evidence.flatMap(e => e.staff.map(d => d.category || "Staff report")));
    for (const label of categories) {
      row(staff, label, evidence.map(e => e.staff.filter(d => (d.category || "Staff report") === label)
        .map(d => [d, d.terms ? Object.values(d.terms).join(". ") : [d.value, d.scope].filter(Boolean).join(" ")])), pair);
    }
    if (!categories.size) staff.append(element("p", "No staff recommendations indexed for these files."));
  }

  const selectors = [get("decision-a"), get("decision-b")];
  const status = get("compare-status");
  function setup(files) {
    if (files.length < 2) throw new Error("Not enough decisions");
    // Start with two documented moving allowances when both are available.
    const params = new URLSearchParams(location.search);
    const examples = ["18173492STE22RH", "20232691STE14RH"];
    const useExamples = !params.has("a") && !params.has("b") && examples.every(id => files.some(f => f.id === id));
    const chosen = useExamples ? pairFor(files, ...examples) : pairFor(files, params.get("a"), params.get("b"));
    const ordered = [...files].sort((x, y) => x.site.localeCompare(y.site, "en", { numeric: true }));
    selectors.forEach((select, i) => {
      select.add(new Option("Choose a decision", ""));
      for (const file of ordered) select.add(new Option(file.site + " · " + file.id, file.id));
      select.value = chosen[i]?.id || "";
      select.addEventListener("change", () => draw(true));
    });
    function draw(changed) {
      const pair = selectors.map(select => files.find(f => f.id === select.value));
      selectors.forEach((select, i) => {
        for (const option of select.options) option.disabled = !option.value || option.value === pair[1-i]?.id;
      });
      const complete = pair.every(Boolean);
      get("compare-result").hidden = !complete;
      if (!complete) {
        status.classList.remove("sr-only");
        status.textContent = "Choose two different indexed decisions. A linked file may no longer be available.";
        return;
      }
      render(pair);
      status.textContent = "Comparing " + pair[0].site + " and " + pair[1].site;
      status.classList.add("sr-only");
      if (changed) {
        const search = new URLSearchParams({ a: pair[0].id, b: pair[1].id });
        history.replaceState(null, "", location.pathname + "?" + search);
      }
    }
    document.querySelector(".compare-pickers").hidden = false;
    draw(false);
    // Layout changes after loading the decisions can displace a deep link.
    const fragment = location.hash.slice(1);
    if (["conditions", "staff", "cost"].includes(fragment) && document.activeElement === document.body) {
      get(fragment).scrollIntoView();
    }
  }
  get("print-compare").addEventListener("click", () => window.print());
  status.textContent = "Loading decisions…";
  fetch("/public/comparisons.json").then(response => {
    if (!response.ok) throw new Error("Unavailable");
    return response.json();
  }).then(setup).catch(() => {
    status.classList.remove("sr-only");
    status.replaceChildren("Comparison unavailable. Try again or ", link("open individual building files", "/buildings"), ".");
  });
})();
