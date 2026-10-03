/* Service worker de Apuntes U.
 *
 * Estrategia:
 *  - navegaciones (HTML): network-first, fallback a cache y por ultimo offline.html.
 *    Asi una recarga siempre trae la version fresca del servidor en desarrollo.
 *  - estaticos y CDN: stale-while-revalidate, sin bloquear la respuesta.
 *  - /media/ (PDFs): nunca se cachean; ocupan mucho y son del usuario.
 *
 * Para invalidar todo despues de un deploy, cambiá CACHE_VERSION.
 * En desarrollo, si ves CSS viejo: DevTools > Application > Service Workers > Unregister.
 */

const CACHE_VERSION = "v1";
const CACHE_ESTATICOS = `apuntes-estaticos-${CACHE_VERSION}`;
const CACHE_NAVEGACION = `apuntes-navegacion-${CACHE_VERSION}`;

const PRECARGA = [
  "/static/css/app.css",
  "/static/js/app.js",
  "/static/offline.html",
  "/",
];

const ORIGENES_EXTERNOS = [
  "https://cdn.jsdelivr.net",
  "https://fonts.googleapis.com",
  "https://fonts.gstatic.com",
];

self.addEventListener("install", (evento) => {
  evento.waitUntil(
    caches
      .open(CACHE_ESTATICOS)
      .then((cache) => cache.addAll(PRECARGA))
      .catch(() => undefined)
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (evento) => {
  evento.waitUntil(
    caches
      .keys()
      .then((claves) =>
        Promise.all(
          claves
            .filter((clave) => !clave.endsWith(CACHE_VERSION))
            .map((clave) => caches.delete(clave))
        )
      )
      .then(() => self.clients.claim())
  );
});

function esEstatico(url) {
  return (
    url.pathname.startsWith("/static/") ||
    ORIGENES_EXTERNOS.includes(url.origin)
  );
}

self.addEventListener("fetch", (evento) => {
  const { request } = evento;
  if (request.method !== "GET") return;

  const url = new URL(request.url);

  // Los PDF subidos por los usuarios no se cachean nunca.
  if (url.pathname.startsWith("/media/")) return;

  if (request.mode === "navigate") {
    evento.respondWith(
      fetch(request)
        .then((respuesta) => {
          const copia = respuesta.clone();
          caches.open(CACHE_NAVEGACION).then((cache) => cache.put(request, copia));
          return respuesta;
        })
        .catch(async () => {
          const cache = await caches.open(CACHE_NAVEGACION);
          return (
            (await cache.match(request)) ||
            (await cache.match("/")) ||
            (await caches.match("/static/offline.html")) ||
            new Response("Sin conexion", {
              status: 503,
              headers: { "Content-Type": "text/plain; charset=utf-8" },
            })
          );
        })
    );
    return;
  }

  if (esEstatico(url)) {
    evento.respondWith(
      caches.match(request).then((cacheada) => {
        const red = fetch(request)
          .then((respuesta) => {
            if (respuesta.ok) {
              const copia = respuesta.clone();
              caches.open(CACHE_ESTATICOS).then((cache) => cache.put(request, copia));
            }
            return respuesta;
          })
          .catch(() => cacheada);
        return cacheada || red;
      })
    );
  }
});
