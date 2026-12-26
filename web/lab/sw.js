const prefix = "ofb-lab-" + self.registration.scope + "-";
const cacheId = prefix + "BUILD_KEY";
const files = LAB_FILES;
const lazy = LAZY_FILES;
self.addEventListener("install", (event) =>
    event.waitUntil(
        (async () => {
            const cache = await caches.open(cacheId);
            await cache.addAll(
                files.map((f) => new Request(f, { cache: "reload" })),
            );
        })(),
    ),
);
self.addEventListener("activate", (event) =>
    event.waitUntil(
        (async () => {
            for (const key of await caches.keys())
                if (key.startsWith(prefix) && key !== cacheId)
                    await caches.delete(key);
            await self.clients.claim();
        })(),
    ),
);
const allowed = new Set(
    [...files, ...lazy].map((f) => new URL(f, self.registration.scope).href),
);
self.addEventListener("fetch", (event) => {
    const r = event.request;
    const url = new URL(r.url);
    url.hash = "";
    if (r.method !== "GET" || !allowed.has(url.href)) return;
    event.respondWith(
        (async () => {
            const cache = await caches.open(cacheId);
            const cached = await cache.match(url.href);
            if (
                cached &&
                !r.url.endsWith("manifest.json") &&
                !r.url.endsWith("studies.html") &&
                r.mode !== "navigate"
            )
                return cached;
            try {
                const response = await fetch(r);
                if (
                    response.ok &&
                    lazy.some(
                        (file) =>
                            r.url ===
                            new URL(file, self.registration.scope).href,
                    )
                )
                    await cache.put(r, response.clone()).catch(() => {});
                return response;
            } catch (error) {
                if (cached) return cached;
                throw error;
            }
        })(),
    );
});
