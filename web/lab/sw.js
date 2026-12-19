const prefix = "ofb-lab-" + self.registration.scope + "-";
const cacheId = prefix + "BUILD_KEY";
const files = LAB_FILES;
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
    files.map((f) => new URL(f, self.registration.scope).href),
);
self.addEventListener("fetch", (event) => {
    const r = event.request;
    if (r.method !== "GET" || !allowed.has(r.url)) return;
    event.respondWith(
        (async () => {
            const cache = await caches.open(cacheId);
            const cached = await cache.match(r);
            if (
                cached &&
                !r.url.endsWith("manifest.json") &&
                r.mode !== "navigate"
            )
                return cached;
            try {
                return await fetch(r);
            } catch (error) {
                if (cached) return cached;
                throw error;
            }
        })(),
    );
});
