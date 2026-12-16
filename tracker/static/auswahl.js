// Auswahlfelder lösen sofort aus; leere Felder bleiben aus der Adresse. Ohne JavaScript bleibt der Knopf „Anzeigen“.
document.querySelectorAll("form.auswahl select").forEach(function (s) {
  s.addEventListener("change", function () {
    Array.prototype.forEach.call(s.form.elements, function (e) { if (e.name && e.value === "") e.disabled = true; });
    s.form.submit();
  });
});
// Nach „Zurück“ (Seite aus dem Cache) gesperrte Felder wieder freigeben.
window.addEventListener("pageshow", function () {
  document.querySelectorAll("form.auswahl [disabled]").forEach(function (e) { e.disabled = false; });
});
