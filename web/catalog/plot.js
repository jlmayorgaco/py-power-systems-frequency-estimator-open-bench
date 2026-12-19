"use strict";
const get = (id) => document.getElementById(id);
const windows238 = {
    pre: "Antes · 20 ms",
    onset: "Inicio · 0–20 ms",
    early: "20–100 ms",
    middle: "100–300 ms",
    late: "300–500 ms",
    post: "0–500 ms",
};
const fill = (id, list, choice) => {
    for (const x of list) get(id).add(new Option(windows238[x] || x, x));
    get(id).value = choice;
};
fill("scenario", DATA.names, "IBR_Fault_v1");
fill("method", DATA.methods, "EKF_Freq");
fill("window", DATA.windows, "post");
let current;
function loadTrace() {
    current = undefined;
    const i = get("scenario").selectedIndex;
    const script = document.createElement("script");
    script.src = "case-" + i + ".js";
    script.onerror = () =>
        (get("status").textContent = "No se pudo abrir la traza.");
    document.head.append(script);
    refresh();
}
function show(i, obj) {
    if (i !== get("scenario").selectedIndex) return;
    current = obj;
    refresh();
}
function samples(k) {
    const raw = Uint8Array.from(atob(current.samples[k]), (c) =>
        c.charCodeAt(0),
    );
    const view = new DataView(raw.buffer);
    return Float64Array.from({ length: raw.length / 8 }, (_, i) =>
        view.getFloat64(8 * i, true),
    );
}
function draw() {
    const c = get("chart"),
        d = window.devicePixelRatio || 1,
        w = c.clientWidth,
        h = c.clientHeight;
    c.width = w * d;
    c.height = h * d;
    const a = c.getContext("2d");
    a.scale(d, d);
    const j = get("method").selectedIndex;
    get("name").textContent = "— " + get("method").value;
    get("status").textContent =
        current === null
            ? "Sin referencia analítica. No se puntúa la reproducción."
            : current === undefined
              ? "Cargando…"
              : "Bloque 0 · " +
                current.status[j] +
                " · 10 kHz · Tiempo relativo al evento u origen convencional (ms) · Entrada " +
                current.input_id.slice(0, 12);
    if (!current) {
        c.style.display = "none";
        return;
    }
    if (!w) {
        c.style.display = "block";
        requestAnimationFrame(draw);
        return;
    }
    const v = samples(0),
        f = samples(1),
        base = samples(DATA.methods.indexOf("ZeroCrossing") + 2),
        y = samples(j + 2);
    const zoom = get("zoom").checked,
        start = zoom ? 2800 : 2500,
        end = zoom ? 3600 : 5500;
    const left = w < 500 ? 62 : 85,
        x = (i) => left + ((w - left - 15) * (i - start)) / (end - start);
    const colors = ["#bff68e", "#ff906d", "#fff"];
    const panels = [
        [v],
        [base, y, f],
        [base.map((z, i) => z - f[i]), y.map((z, i) => z - f[i])],
    ];
    a.font = "12px system-ui";
    panels.forEach((lines, k) => {
        const top = k * 123 + 33,
            bottom = top + 85;
        let min = Infinity,
            max = -Infinity;
        for (const line of lines)
            for (let i = start; i <= end; i++)
                if (Number.isFinite(line[i])) {
                    min = Math.min(min, line[i]);
                    max = Math.max(max, line[i]);
                }
        if (!Number.isFinite(min)) {
            min = -1;
            max = 1;
        }
        const pad = Math.max(0.01, (max - min) * 0.07);
        min -= pad;
        max += pad;
        const height = (z) => bottom - ((z - min) / (max - min)) * 85;
        a.fillStyle = "#d6e5f1";
        a.textAlign = "left";
        a.fillText(
            ["Voltaje (pu)", "Frecuencia (Hz)", "Error (Hz)"][k],
            0,
            top - 9,
        );
        a.lineWidth = 1;
        a.strokeStyle = "#31516b";
        a.setLineDash([]);
        for (const v of [min, (min + max) / 2, max]) {
            const yy = height(v);
            a.textAlign = "right";
            a.fillText(
                (Math.abs(v) < 0.005 ? 0 : v).toFixed(2),
                left - 7,
                yy + 4,
            );
            a.beginPath();
            a.moveTo(left, yy);
            a.lineTo(w - 15, yy);
            a.stroke();
        }
        const step = zoom ? 200 : w < 500 ? 1000 : 500;
        for (let i = start; i <= end; i += step) {
            a.strokeStyle = i === 3000 ? "#a4c0d6" : "#294962";
            a.beginPath();
            a.moveTo(x(i), top);
            a.lineTo(x(i), bottom);
            a.stroke();
            if (k === 2) {
                a.textAlign = "center";
                a.fillText((i - 3000) / 10, x(i), bottom + 22);
            }
        }
        lines.forEach((line, n) => {
            a.beginPath();
            a.lineWidth = 1.6;
            a.strokeStyle = k === 0 ? "#65dffa" : colors[n];
            a.setLineDash(n === 2 ? [6, 4] : []);
            let pen = false;
            for (let i = start; i <= end; i++) {
                if (!Number.isFinite(line[i])) {
                    pen = false;
                    continue;
                }
                if (pen) a.lineTo(x(i), height(line[i]));
                else a.moveTo(x(i), height(line[i]));
                pen = true;
            }
            a.stroke();
        });
    });
}
function refresh() {
    const rows = DATA.rows.filter(
        (r) =>
            r.scenario === get("scenario").value &&
            r.window === get("window").value &&
            r.budget === get("budget").value,
    );
    const fmt = (v) =>
        v === ""
            ? "—"
            : Number(v).toLocaleString("es-ES", { maximumFractionDigits: 6 });
    const body = document.querySelector("tbody");
    body.replaceChildren();
    for (const r of rows) {
        const row = body.insertRow(),
            b = document.createElement("button");
        b.textContent = r.method;
        b.onclick = () => {
            get("method").value = r.method;
            refresh();
            get("method").focus();
        };
        row.insertCell().append(b);
        for (const s of [
            r.planned,
            r.failed,
            r.eligible_blocks,
            fmt(r.mean),
            fmt(r.mcse),
            fmt(r.p95_abs),
        ])
            row.insertCell().textContent = s;
        if (r.method === get("method").value) {
            row.className = "active";
            get("title").textContent =
                r.method +
                " · " +
                r.nominal +
                " Hz · " +
                (r.stratum === "test" ? "prueba" : "calibración");
            get("decision").textContent =
                r.published === "1"
                    ? r.eligible_blocks +
                      " de " +
                      r.planned +
                      " bloques elegibles. Δ RMSE de " +
                      fmt(r.mean) +
                      " Hz frente a ZeroCrossing."
                    : r.planned === "0"
                      ? "Combinación excluida por el protocolo."
                      : "Comparación retenida. Consulta el presupuesto, la cobertura y los fallos.";
        }
    }
    draw();
}
get("scenario").onchange = loadTrace;
for (const id of ["window", "method", "budget"]) get(id).onchange = refresh;
get("zoom").onchange = draw;
window.onresize = draw;
loadTrace();
