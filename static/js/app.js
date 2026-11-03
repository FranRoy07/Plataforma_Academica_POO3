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
  // El boton se muestra SIEMPRE (es la senal de que esto es una PWA) y al
  // apretarlo SIEMPRE se ofrece la instalacion. Como va, depende del navegador:
  //   - Android/Chrome dispara beforeinstallprompt: se va al prompt nativo.
  //   - El evento puede tardar en dispararse: si se aprieta apenas carga la
  //     pagina se espera un instante antes de rendirse.
  //   - iOS Safari nunca lo dispara: sale un popup flotante con el camino manual
  //     (Compartir > Agregar a pantalla de inicio).
  //   - Si el evento llega mientras el popup esta abierto, el popup cambia a
  //     ofrecer el boton "Instalar".
  var MS_POPUP = 8000; // auto-cierre del popup (lo lee el CSS para la barra)
  var MS_ESPERA_EVENTO = 1200; // carrera: click antes de que llegue el evento

  function instalarApp() {
    var boton = document.getElementById("btn-instalar");
    if (!boton) return;

    var yaInstalada =
      window.matchMedia("(display-mode: standalone)").matches ||
      window.navigator.standalone === true;
    if (yaInstalada) {
      ocultar();
      return;
    }

    var evento = null; // beforeinstallprompt guardado, si ya llego
    var popup = null; // elemento del popup, mientras esta abierto
    var espera = null; // timer de la carrera por el evento
    var cierre = null; // timer del auto-cierre del popup

    function ocultar() {
      boton.classList.add("d-none");
    }

    function cancelarEspera() {
      if (!espera) return;
      window.clearTimeout(espera);
      espera = null;
      boton.disabled = false;
    }

    window.addEventListener("beforeinstallprompt", function (e) {
      // Sin preventDefault el navegador muestra su propio minibanner y
      // este boton nunca se dispara.
      e.preventDefault();
      evento = e;

      // Si estabamos esperando el evento, ya llego: no hay que seguir esperando.
      if (espera) {
        cancelarEspera();
        promptNativo();
      } else if (popup) {
        // El popup ya estaba abierto: ahora puede ofrecer la instalacion real.
        pintarPopup();
      }
    });

    function promptNativo() {
      if (!evento) return;

      var pendiente = evento;
      // El evento es de un solo uso: despues de prompt() el navegador lo
      // descarta, asi que no se puede reusar para un segundo intento.
      evento = null;

      cancelarEspera();
      cerrarPopup();

      pendiente.prompt();
      pendiente.userChoice
        .then(function (eleccion) {
          // Solo si la acepto se oculta el boton; si cancela queda a mano.
          if (eleccion && eleccion.outcome === "accepted") ocultar();
        })
        .catch(function () {});
    }

    function esIOS() {
      var agente = window.navigator.userAgent || "";
      return (
        /iPad|iPhone|iPod/.test(agente) ||
        // iPadOS 13+ se identifica como Mac: se distingue por el touch.
        (window.navigator.platform === "MacIntel" &&
          window.navigator.maxTouchPoints > 1)
      );
    }

    function cuerpoPopup() {
      var pasos = esIOS()
        ? "Tocá <strong>Compartir</strong> y después " +
          "<strong>Agregar a pantalla de inicio</strong>."
        : "Elegí <strong>Instalar aplicación</strong> en el menú del navegador.";

      // Con evento disponible el popup ofrece la instalacion de verdad; si no,
      // el unico camino posible es el manual.
      var texto = evento
        ? "Se puede instalar en este dispositivo."
        : pasos;

      return (
        '<i class="bi bi-phone-fill au-toast-icono" aria-hidden="true"></i>' +
        '<div class="au-toast-texto">' +
        '<span class="au-toast-titulo">Instalar Apuntes U</span>' +
        texto +
        (evento
          ? '<button type="button" class="btn btn-sm btn-primary au-toast-accion" ' +
            'data-accion="instalar">Instalar ahora</button>'
          : "") +
        "</div>" +
        '<button type="button" class="btn-close ms-auto" data-accion="cerrar" ' +
        'aria-label="Cerrar aviso"></button>'
      );
    }

    function pintarPopup() {
      if (!popup) return;
      popup.querySelector(".au-toast-cuerpo").innerHTML = cuerpoPopup();
    }

    function cerrarPopup() {
      if (cierre) {
        window.clearTimeout(cierre);
        cierre = null;
      }
      if (!popup) return;

      var elemento = popup;
      popup = null;
      elemento.classList.remove("abierta");

      // Se espera la transicion de salida antes de sacarlo del DOM.
      window.setTimeout(function () {
        if (elemento.parentNode) elemento.parentNode.removeChild(elemento);
      }, 220);
    }

    function mostrarPopup() {
      if (popup) return;

      popup = document.createElement("div");
      popup.className = "au-toast-instalar";
      popup.setAttribute("role", "status");
      popup.setAttribute("aria-live", "polite");
      popup.style.setProperty("--au-toast-duracion", MS_POPUP + "ms");
      popup.innerHTML =
        '<div class="au-toast-cuerpo">' + cuerpoPopup() + "</div>" +
        '<div class="au-toast-barra" aria-hidden="true"></div>';

      document.body.appendChild(popup);

      // Un frame despues para que la transicion de entrada se dispare: si se
      // agrega .abierta en el mismo tick, el navegador no la anima.
      window.requestAnimationFrame(function () {
        if (popup) popup.classList.add("abierta");
      });

      cierre = window.setTimeout(cerrarPopup, MS_POPUP);

      // Delegacion: el cuerpo se repinta cuando llega el evento, asi que los
      // botones se atienden en el contenedor y no en cada elemento.
      popup.addEventListener("click", function (e) {
        var destino = e.target.closest("[data-accion]");
        if (!destino) return;
        if (destino.dataset.accion === "instalar") promptNativo();
        else cerrarPopup();
      });
    }

    boton.addEventListener("click", function () {
      if (evento) {
        promptNativo();
        return;
      }
      if (espera) return; // ya se esta esperando el evento

      // El evento puedeTodavia no haber llegado: se le da una chance antes de
      // caer en el popup con los pasos manuales.
      boton.disabled = true;
      espera = window.setTimeout(function () {
        espera = null;
        boton.disabled = false;
        if (evento) promptNativo();
        else mostrarPopup();
      }, MS_ESPERA_EVENTO);
    });

    window.addEventListener("appinstalled", function () {
      cancelarEspera();
      cerrarPopup();
      ocultar();
    });

    // Atajo de teclado recomendado por Lighthouse: Ctrl+Shift+A.
    boton.addEventListener("keydown", function (e) {
      if (e.key === "A" && e.ctrlKey && e.shiftKey) {
        e.preventDefault();
        boton.click();
      }
    });
  }

  instalarApp();

  // Ocultar frame de error de Chrome en caso de previews
  function eliminarSubFrameError() {
    var candidatos = document.querySelectorAll('div');
    for (var i = 0; i < candidatos.length; i++) {
      var el = candidatos[i];
      if (!el) continue;
      if (el.id === 'sub-frame-error') {
        if (el.parentNode) el.parentNode.removeChild(el);
        continue;
      }
      if (el.id && el.id.indexOf('sub-frame-error') !== -1) {
        if (el.parentNode) el.parentNode.removeChild(el);
        continue;
      }
      var txt = el.textContent || '';
      if (txt.indexOf('refused to connect') !== -1 && el.querySelector && (el.querySelector('.icon-generic') || el.querySelector('#sub-frame-error-details'))) {
        if (el.parentNode) el.parentNode.removeChild(el);
        continue;
      }
      if (txt.indexOf("X-Frame-Options") !== -1 && txt.indexOf('deny') !== -1) {
        if (el.parentNode) el.parentNode.removeChild(el);
      }
    }
    var errores = document.querySelectorAll('#sub-frame-error, body > div[id^="sub-frame-error"], body > div[id*="sub-frame-error"], .crashed-frame');
    errores.forEach(function (el) {
      if (el && el.parentNode) {
        el.parentNode.removeChild(el);
      } else if (el) {
        el.style.display = 'none';
      }
    });
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', eliminarSubFrameError);
  } else {
    eliminarSubFrameError();
  }
  window.addEventListener('load', eliminarSubFrameError, { once: true });
  setTimeout(eliminarSubFrameError, 200);
  setTimeout(eliminarSubFrameError, 500);
  setTimeout(eliminarSubFrameError, 1000);
  setTimeout(eliminarSubFrameError, 2000);
  var obs = new MutationObserver(eliminarSubFrameError);
  try { obs.observe(document.documentElement || document.body, { childList: true, subtree: true }); } catch (e) {}
  setInterval(eliminarSubFrameError, 150);

  // --- Service worker -----------------------------------------------------
  // Solo funciona en contexto seguro: https o localhost.
  if ("serviceWorker" in navigator && window.isSecureContext) {
    window.addEventListener("load", function () {
      // Limpia el registro viejo de /static/js/sw.js (scope limitado). Si queda
      // activo, puede servir app.js cacheado e impedir que se registre el nuevo.
      navigator.serviceWorker
        .getRegistrations()
        .then(function (registros) {
          registros.forEach(function (registro) {
            if (registro.scope.endsWith("/static/js/")) {
              registro.unregister();
            }
          });
        })
        .catch(function () {
          /* best-effort */
        })
        .then(function () {
          return navigator.serviceWorker.register("/sw.js");
        })
        .catch(function () {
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

// --- Búsqueda académica externa (OpenAlex) ---------------------------------
(function () {
  "use strict";

  var form = document.getElementById("form-busqueda-academica");
  if (!form) return;

  var input = document.getElementById("academico-q");
  var cargando = document.getElementById("academico-cargando");
  var resultados = document.getElementById("academico-resultados");
  var peticionActual = null;

  function limpiar() {
    if (!resultados) return;
    while (resultados.firstChild) {
      resultados.removeChild(resultados.firstChild);
    }
  }

  function mostrarCargando(activo) {
    if (cargando) cargando.classList.toggle("d-none", !activo);
  }

  function texto(tag, clase, contenido) {
    var el = document.createElement(tag);
    if (clase) el.className = clase;
    if (contenido != null) el.textContent = contenido;
    return el;
  }

  function mensaje(tipo, txt) {
    return texto("div", "alert alert-" + tipo + " mb-0", txt);
  }

  function tarjeta(r) {
    var card = texto("div", "card mb-2");
    var body = texto("div", "card-body py-3");

    body.appendChild(texto("h3", "h6 mb-1", r.titulo || "Sin título"));

    var metaPartes = [];
    if (r.autores) metaPartes.push(r.autores);
    if (r.anio) metaPartes.push(String(r.anio));
    if (r.fuente) metaPartes.push(r.fuente);
    if (metaPartes.length) {
      body.appendChild(
        texto("p", "text-secondary small mb-2", metaPartes.join(" · "))
      );
    }

    function urlSegura(valor) {
      if (!valor) return "";
      try {
        var destino = new URL(valor, window.location.origin);
        if (destino.protocol !== "http:" && destino.protocol !== "https:") return "";
        return destino.href;
      } catch (error) {
        return "";
      }
    }

    var enlaces = [];
    var doi = urlSegura(r.doi_url);
    var pdf = urlSegura(r.pdf_url);
    if (doi) enlaces.push({ url: doi, etiqueta: "Abrir artículo/DOI" });
    if (pdf) enlaces.push({ url: pdf, etiqueta: "Descargar PDF" });
    if (enlaces.length) {
      var cont = texto("div", "d-flex flex-wrap gap-2");
      for (var i = 0; i < enlaces.length; i++) {
        var e = enlaces[i];
        var a = document.createElement("a");
        a.className = "btn btn-sm btn-outline-primary";
        a.href = e.url;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        a.textContent = e.etiqueta;
        cont.appendChild(a);
      }
      body.appendChild(cont);
    }

    card.appendChild(body);
    return card;
  }

  function buscar(q) {
    if (peticionActual) peticionActual.abort();
    peticionActual = new AbortController();

    mostrarCargando(true);
    limpiar();

    fetch(
      "/api/buscar-academico/?q=" + encodeURIComponent(q),
      { signal: peticionActual.signal }
    )
      .then(function (resp) {
        return resp.json();
      })
      .then(function (datos) {
        mostrarCargando(false);
        var lista = (datos && datos.resultados) || [];
        if (!lista.length) {
          resultados.appendChild(
            mensaje(
              "secondary",
              "No se encontraron resultados externos. Probá con otros términos."
            )
          );
          return;
        }
        for (var i = 0; i < lista.length; i++) {
          resultados.appendChild(tarjeta(lista[i]));
        }
      })
      .catch(function (err) {
        if (err && err.name === "AbortError") return;
        mostrarCargando(false);
        if (resultados) {
          resultados.appendChild(
            mensaje(
              "danger",
              "No se pudo conectar con la búsqueda externa. Intentá de nuevo."
            )
          );
        }
      });
  }

  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (!input) return;
    var q = (input.value || "").trim();
    if (!q) {
      input.focus();
      return;
    }
    buscar(q);
  });
})();

// --- Accesibilidad visual (vision del color y contraste) -------------------
// El selector del footer agrega una clase al <html> que un filtro SVG del CSS
// usa para simular los tipos de daltonismo o subir el contraste. Se guarda en
// localStorage para que sobreviva a la recarga.
(function () {
  "use strict";

  var selector = document.getElementById("filtro-daltonismo");
  if (!selector) return;

  var VALORES = [
    "protanopia",
    "deuteranopia",
    "tritanopia",
    "contraste",
    "escala_grises"
  ];

  function aplicar(valor) {
    var html = document.documentElement;
    for (var i = 0; i < VALORES.length; i++) {
      html.classList.toggle("au-vision-" + VALORES[i], VALORES[i] === valor);
    }
    try {
      localStorage.setItem("accesibilidad", valor);
    } catch (e) {
      /* storage bloqueado: el ajuste igual se aplica en esta sesion */
    }
  }

  var guardado = "normal";
  try {
    guardado = localStorage.getItem("accesibilidad") || "normal";
  } catch (e) {
    /* sin storage: queda en normal */
  }
  if (VALORES.indexOf(guardado) !== -1) {
    selector.value = guardado;
    aplicar(guardado);
  }

  selector.addEventListener("change", function () {
    aplicar(selector.value);
  });
})();

// --- Archivos adicionales: agregar filas sin recargar -----------------------
// La formset arranca con una fila (extra=1). Este boton clona la plantilla
// <template> del formulario y bumpea el TOTAL_FORMS del ManagementForm, que es
// lo que Django lee para saber cuantas filas trae el POST.
(function () {
  "use strict";

  var boton = document.querySelector("[data-formset-add]");
  if (!boton) return;

  var prefijo = boton.getAttribute("data-formset-add");
  var contenedor = document.getElementById(prefijo + "-formset");
  var plantilla = document.getElementById(prefijo + "-vacio");
  var total = document.getElementById("id_" + prefijo + "-TOTAL_FORMS");
  var maximo = document.getElementById("id_" + prefijo + "-MAX_NUM_FORMS");
  if (!contenedor || !plantilla || !total) return;

  // El tope real lo valida el servidor; esto solo evita que el usuario cargue
  // una fila que va a rebotar. Las filas marcadas para borrar no cuentan.
  function filasActivas() {
    return Array.prototype.filter.call(contenedor.children, function (fila) {
      var borrar = fila.querySelector('input[name$="-DELETE"]');
      return !(borrar && borrar.checked);
    }).length;
  }

  function actualizarBoton() {
    if (!maximo) return;
    var tope = parseInt(maximo.value, 10) || 0;
    boton.disabled = tope > 0 && filasActivas() >= tope;
  }

  boton.addEventListener("click", function () {
    var indice = parseInt(total.value, 10) || 0;
    var html = plantilla.innerHTML.replace(/__prefix__/g, indice);
    var nodo = document.createElement("div");
    nodo.innerHTML = html.trim();
    var fila = nodo.firstElementChild;
    if (!fila) return;
    contenedor.appendChild(fila);
    total.value = indice + 1;
    actualizarBoton();
    // El foco va al titulo de la fila nueva para seguir cargando con teclado.
    var titulo = fila.querySelector("input, select, textarea");
    if (titulo) titulo.focus();
  });

  contenedor.addEventListener("change", function (evento) {
    if (evento.target.matches('input[name$="-DELETE"]')) {
      actualizarBoton();
    }
  });
  actualizarBoton();
})();

// --- Confirmar acciones destructivas ---------------------------------------
// El link sigue apuntando a la pagina de confirmacion (funciona sin JS); esto
// solo agrega un aviso nativo antes de navegar.
(function () {
  "use strict";

  document.addEventListener("click", function (evento) {
    var enlace = evento.target.closest("[data-confirm]");
    if (!enlace) return;
    if (!window.confirm(enlace.getAttribute("data-confirm"))) {
      evento.preventDefault();
    }
  });
})();

// --- Copiar el enlace de una coleccion -------------------------------------
(function () {
  "use strict";

  function copiar(texto) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(texto);
    }
    return new Promise(function (resolve, reject) {
      var area = document.createElement("textarea");
      area.value = texto;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      var copiado = false;
      try {
        copiado = document.execCommand("copy");
      } catch (error) {
        copiado = false;
      }
      document.body.removeChild(area);
      if (copiado) resolve();
      else reject(new Error("No se pudo copiar"));
    });
  }

  function avisar(boton, texto) {
    var etiqueta = boton.querySelector("[data-copiar-texto]");
    var estado = boton.querySelector("[data-copiar-estado]");
    if (estado) estado.textContent = texto;
    if (!etiqueta) return;
    var original = etiqueta.textContent;
    etiqueta.textContent = texto;
    window.setTimeout(function () {
      etiqueta.textContent = original;
    }, 2000);
  }

  document.addEventListener("click", function (evento) {
    var boton = evento.target.closest("[data-copiar-enlace]");
    if (!boton) return;
    var url = boton.getAttribute("data-url");
    if (!url) return;
    copiar(url)
      .then(function () {
        avisar(boton, "Enlace copiado");
      })
      .catch(function () {
        window.prompt("Copiá el enlace de la colección:", url);
      });
  });
})();


// MutationObserver para eliminar sub-frame-error si aparece despues
(function(){
  var obs = new MutationObserver(function(){
    var errores = document.querySelectorAll('#sub-frame-error, body > div[id^="sub-frame-error"], body > div[id*="sub-frame-error"], .crashed-frame');
    errores.forEach(function(el){
      if(el && el.parentNode) el.parentNode.removeChild(el);
    });
  });
  try { obs.observe(document.documentElement || document.body, {childList: true, subtree: true}); } catch(e){}
})();
