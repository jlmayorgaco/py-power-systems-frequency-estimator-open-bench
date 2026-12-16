/* Progressive enhancement. The complete catalog is rendered in the page. */
(function () {
  "use strict";

  function matches(text, kind, query, selectedKind) {
    const terms = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
    return (selectedKind === "all" || selectedKind === kind) &&
      terms.every(function (term) { return text.toLowerCase().includes(term); });
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { matches: matches };
  }
  function initialize() {
    const controls = document.getElementById("catalog-controls");
    const query = document.getElementById("catalog-query");
    const kind = document.getElementById("catalog-kind");
    const count = document.getElementById("catalog-count");
    const list = document.getElementById("catalog-entries");
    if (!controls || !query || !kind || !count || !list || controls.catalogReady) return;
    controls.catalogReady = true;
    const entries = Array.from(list.querySelectorAll("[data-catalog-entry]"));

    function update() {
      let visible = 0;
      entries.forEach(function (entry) {
        const match = matches(entry.textContent, entry.dataset.kind, query.value, kind.value);
        entry.hidden = !match;
        if (match) visible += 1;
      });
      count.textContent = visible === 0 ? "No matching entries." :
        visible + " of " + entries.length + " entries shown.";
    }
    const selection = new URLSearchParams(globalThis.location?.search || "").get("kind");
    if (["method", "scenario", "field"].includes(selection)) kind.value = selection;
    query.addEventListener("input", update);
    kind.addEventListener("change", update);
    update();
    controls.hidden = false;
  }

  if (typeof document === "undefined") return;
  if (typeof document$ !== "undefined") {
    document$.subscribe(initialize);
  } else {
    initialize();
  }
}());
