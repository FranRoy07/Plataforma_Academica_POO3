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

  // --- Instalar la app (PWA) ---------------------------------------------
  // Solo Android/Chrome dispara beforeinstallprompt. En iOS no existe: se
  // instala desde Safari > Compartir > Agregar a pantalla de inicio, asi que
  // el boton se queda oculto ahi en lugar de prometer algo que no ocurre.
  function instalarApp() {
    var boton = document.getElementById("btn-instalar");
    if (!boton) return;

    var yaInstalada =
      window.matchMedia("(display-mode: standalone)").matches ||
      window.navigator.standalone === true;
    if (yaInstalada) return;

    var evento = null;

    window.addEventListener("beforeinstallprompt", function (e) {
      // Sin preventDefault el navegador muestra su propio minibanner y
      // este boton nunca se dispara.
      e.preventDefault();
      evento = e;
      boton.classList.remove("d-none");
    });

    function ocultar() {
      boton.classList.add("d-none");
    }

    boton.addEventListener("click", function () {
      if (!evento) return;

      evento.prompt();
      evento.userChoice
        .then(function (eleccion) {
          // Si eligio "cancelar" dejamos el boton a mano para reintentar.
          if (eleccion && eleccion.outcome === "accepted") ocultar();
        })
        .catch(function () {})
        .then(function () {
          evento = null;
        });
    });

    window.addEventListener("appinstalled", ocultar);

    // Atajo de teclado recomendado por Lighthouse: Ctrl+Shift+A.
    boton.addEventListener("keydown", function (e) {
      if (e.key === "A" && e.ctrlKey && e.shiftKey) {
        e.preventDefault();
        boton.click();
      }
    });
  }

  instalarApp();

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

// Toggle de visibilidad de contrasenas
(function () {
  function setupToggle(input) {
    if (!input) return;
    if (input.dataset.passwordToggleSetup) return;
    input.dataset.passwordToggleSetup = "1";
    var wrapper = input.parentNode;
    if (!wrapper.classList.contains("input-group")) {
      wrapper = document.createElement("div");
      wrapper.className = "input-group";
      input.parentNode.insertBefore(wrapper, input);
      wrapper.appendChild(input);
    }
    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "btn btn-outline-secondary";
    btn.setAttribute("aria-label", "Mostrar contrasena");
    btn.innerHTML = "<i class=\"bi bi-eye\" aria-hidden=\"true\"></i>";
    btn.addEventListener("click", function () {
      var visible = input.type === "text";
      input.type = visible ? "password" : "text";
      btn.setAttribute("aria-label", visible ? "Mostrar contrasena" : "Ocultar contrasena");
      btn.innerHTML = visible ? "<i class=\"bi bi-eye\" aria-hidden=\"true\"></i>" : "<i class=\"bi bi-eye-slash\" aria-hidden=\"true\"></i>";
    });
    wrapper.appendChild(btn);
  }
  function init() {
    document.querySelectorAll("input[type=\"password\"]").forEach(setupToggle);
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
  // Para formularios dinamicos
  document.addEventListener("htmx:afterSettle", init);
})();

