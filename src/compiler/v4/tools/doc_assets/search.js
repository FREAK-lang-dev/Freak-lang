// freak doc - client-side search over search-index.js.
// Rows are [name, kind, module, href, summary]. Shipped inside freak-doc
// by build_doc.py; edit here, not in generated output.
(function () {
  "use strict";
  var input = document.getElementById("search");
  var box = document.getElementById("results");
  if (!input || !box) return;
  var selected = -1;

  function score(row, query) {
    var name = row[0].toLowerCase();
    var full = (row[2] ? row[2] + "::" : "") + name;
    if (name === query) return 0;
    if (name.indexOf(query) === 0) return 1;
    if (name.indexOf(query) >= 0) return 2;
    if (full.indexOf(query) >= 0) return 3;
    if (row[4].toLowerCase().indexOf(query) >= 0) return 4;
    return -1;
  }

  function render() {
    var query = input.value.trim().toLowerCase();
    box.textContent = "";
    selected = -1;
    if (!query || !window.FREAK_DOC_INDEX) return;
    var hits = [];
    window.FREAK_DOC_INDEX.forEach(function (row) {
      var s = score(row, query);
      if (s >= 0) hits.push([s, row]);
    });
    hits.sort(function (a, b) { return a[0] - b[0] || a[1][0].length - b[1][0].length; });
    hits.slice(0, 30).forEach(function (hit) {
      var row = hit[1];
      var a = document.createElement("a");
      a.href = row[3];
      a.title = row[4];
      var kind = document.createElement("span");
      kind.className = "kind";
      kind.textContent = row[1];
      a.appendChild(kind);
      a.appendChild(document.createTextNode((row[2] ? row[2] + "::" : "") + row[0]));
      box.appendChild(a);
    });
    if (!box.children.length) box.textContent = "No match. Even Yuuko can't find it.";
  }

  function move(step) {
    var links = box.querySelectorAll("a");
    if (!links.length) return;
    if (selected >= 0) links[selected].classList.remove("sel");
    selected = (selected + step + links.length) % links.length;
    links[selected].classList.add("sel");
    links[selected].scrollIntoView({ block: "nearest" });
  }

  input.addEventListener("input", render);
  input.addEventListener("keydown", function (event) {
    if (event.key === "ArrowDown") { move(1); event.preventDefault(); }
    else if (event.key === "ArrowUp") { move(-1); event.preventDefault(); }
    else if (event.key === "Enter") {
      var links = box.querySelectorAll("a");
      var target = links[selected >= 0 ? selected : 0];
      if (target) window.location.href = target.href;
    } else if (event.key === "Escape") { input.value = ""; render(); input.blur(); }
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "/" && document.activeElement !== input) {
      event.preventDefault();
      input.focus();
    }
  });
})();
