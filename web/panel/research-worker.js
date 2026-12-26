/* Dedicated worker. Only distributor-pinned Python packages may be unpacked. */
const engines = RESEARCH_MODULES;
const root = new URL("pyodide-PYODIDE_VERSION/", self.location.href).href;
let python, mode;
async function setup(kind) {
    if (!Object.hasOwn(engines, kind)) throw Error("Unknown protocol");
    const source = engines[kind];
    const response = await fetch(source.file);
    if (!response.ok) throw Error("Study package unavailable");
    const bytes = await response.arrayBuffer();
    const actual = Array.from(
        new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
        (v) => v.toString(16).padStart(2, "0"),
    ).join("");
    if (actual !== source.sha256) throw Error("Mismatched study package");
    importScripts(root + "pyodide.js");
    python = await loadPyodide({ indexURL: root });
    await python.loadPackage("numpy");
    python.unpackArchive(bytes, "zip");
    python.runPython(
        kind === "panel" ? "import runtime" : "import registry_runtime, json",
    );
    mode = kind;
}
self.onmessage = async ({ data }) => {
    try {
        const { kind, id, block, methods, plot } = data;
        if (!python) await setup(kind);
        if (mode !== kind) throw Error("Protocol changed");
        for (const [key, path, max] of [
            ["playback", "/tmp/case7.csv", 45_000_000],
            ["weights", "/tmp/pi-gru.npz", 1_000_000],
        ]) {
            if (data[key] && !python.FS.analyzePath(path).exists) {
                if (data[key].size > max || data[key].size === 0)
                    throw Error("Check local file size");
                python.FS.writeFile(
                    path,
                    new Uint8Array(await data[key].arrayBuffer()),
                );
            }
        }
        python.globals.set(
            "playback_path",
            data.playback ? "/tmp/case7.csv" : null,
        );
        python.globals.set("case_id", id);
        python.globals.set("block_id", block);
        python.globals.set("show_plot", !!plot);
        python.globals.set("selected_json", JSON.stringify(methods));
        python.globals.set("progress", (method) =>
            self.postMessage({ progress: method }),
        );
        const raw = python.runPython(
            kind === "panel"
                ? "runtime.run(case_id, block_id, progress, show_plot)"
                : "registry_runtime.run(case_id, block_id, json.loads(selected_json), playback_path)",
        );
        self.postMessage({ result: JSON.parse(raw) });
    } catch (error) {
        self.postMessage({ error: String(error).slice(-420) });
    }
};
