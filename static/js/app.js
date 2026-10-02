/* Comportamiento del cliente: tema claro/oscuro y registro del service worker. */

(function () {
  "use strict";

  // --- Tema ---------------------------------------------------------------
  var BOTONES = document.querySelectorAll("[data-bs-theme-value]");

  function aplicarTema(tema) {
    document.documentElement.setAttribute("data-bs-theme", tema);
    try {
      localStorage.setItem("tema", tema);
    } catch (e) {
      /* modo privado o storage bloqueado: el tema igual funciona */
    }
  }

  Array.prototype.forEach.call(BOTONES, function (boton) {
    boton.addEventListener("click", function () {
      var actual = document.documentElement.getAttribute("data-bs-theme");
      aplicarTema(actual === "dark" ? "light" : "dark");
    });
  });

  // Sigue al sistema mientras el usuario no haya elegido manualmente.
  if (window.matchMedia) {
    var consulta = window.matchMedia("(prefers-color-scheme: dark)");
    var alCambiar = function (evento) {
      var guardado = null;
      try {
        guardado = localStorage.getItem("tema");
      } catch (e) {
        return;
      }
      if (!guardado) {
        document.documentElement.setAttribute(
          "data-bs-theme",
          evento.matches ? "dark" : "light"
        );
      }
    };
    if (consulta.addEventListener) {
      consulta.addEventListener("change", alCambiar);
    } else if (consulta.addListener) {
      consulta.addListener(alCambiar);
    }
  }

  // --- Service worker -----------------------------------------------------
  // Solo funciona en contexto seguro: https o localhost.
  if ("serviceWorker" in navigator && window.isSecureContext) {
    window.addEventListener("load", function () {
      navigator.serviceWorker.register("/static/js/sw.js").catch(function () {
        /* sin service worker la app sigue funcionando normal */
      });
    });
  }
})();
