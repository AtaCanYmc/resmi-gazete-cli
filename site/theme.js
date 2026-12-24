// Kayıtlı tema, ilk boyamadan önce uygulanır.
(function () {
  try {
    const stored = localStorage.getItem("color-scheme");
    if (stored === "light" || stored === "dark") {
      document.querySelector('meta[name="color-scheme"]').content = stored;
    }
  } catch (e) {
    // Depolama kapalıysa sistem teması geçerli kalır.
  }
})();
