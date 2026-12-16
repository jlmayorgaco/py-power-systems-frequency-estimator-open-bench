/* The plotted source is a verified, saved two-trial quickstart. No server or remote data. */
(() => {
  "use strict";
  const find = id => document.getElementById(id);
  const trace = window.ofbTrace;
  const cursor = find("cursor");
  const svgNS = "http://www.w3.org/2000/svg";
  const shape = (parent, tag, attributes, label = "") => {
    const el = document.createElementNS(svgNS, tag);
    for (const [key, value] of Object.entries(attributes)) el.setAttribute(key, value);
    el.textContent = label;
    parent.append(el);
    return el;
  };

  function chart(container, keys, range, ticks, axis) {
    const host = find(container);
    const svg = shape(host, "svg", {role: "img", "aria-label": axis});
    const left = 33, width = 660, height = 136;
    const last = trace.series.voltage.length - 1;
    const x = index => index * width / last;
    const y = value => (range[1] - value) / (range[1] - range[0]) * height;
    const group = shape(svg, "g", {transform: "translate(" + left + ",10)"});
    const text = (x, y, value, anchor = "middle") =>
      shape(group, "text", {x, y, "text-anchor": anchor}, value);

    for (const v of ticks) {
      shape(group, "line", {x1: 0, x2: width, y1: y(v), y2: y(v), class: "grid"});
      text(-10, y(v) + 4, v, "end");
    }
    for (const ms of [-40, -20, 0, 20, 40, 60, 80, 100]) {
      const p = x((ms - trace.startMs) * trace.samplesPerMs);
      shape(group, "line", {x1: p, x2: p, y1: 0, y2: height, class: ms ? "grid" : "event"});
      if (container === "frequency") text(p, height + 20, ms);
    }
    for (const key of keys) {
      const points = trace.series[key].map((value, i) => x(i).toFixed(2) + "," + y(value).toFixed(2));
      shape(group, "polyline", {points: points.join(" "), class: "trace " + key});
    }
    const mark = shape(group, "line", {y1: 0, y2: height, class: "crosshair"});
    const dots = keys.map(key => shape(group, "ellipse", {rx: 4, ry: 4, class: key}));
    // Keep tick labels and markers readable on narrow phones.
    const resize = () => {
      const w = host.clientWidth;
      const plotWidth = Math.max(160, w - left - 15);
      const factor = plotWidth / width;
      svg.setAttribute("viewBox", "0 0 " + w + " " + (height + (container === "frequency" ? 38 : 15)));
      group.setAttribute("transform", "translate(" + left + ",10) scale(" + factor + ",1)");
      group.querySelectorAll("text").forEach(label => {
        const x = label.x.baseVal[0].value;
        label.setAttribute("transform", "translate(" + x + " 0) scale(" + 1/factor + " 1) translate(" + -x + " 0)");
      });
      dots.forEach(dot => dot.setAttribute("rx", 4 / factor));
    };
    new ResizeObserver(resize).observe(host);
    const select = event => {
      const f = (event.clientX - svg.getBoundingClientRect().left - left) / (host.clientWidth - left - 15);
      cursor.value = Math.round(f * last);
      refresh();
    };
    svg.addEventListener("pointerdown", select);
    svg.addEventListener("pointermove", e => { if (e.pointerType === "mouse") select(e); });
    return index => {
      mark.setAttribute("x1", x(index));
      mark.setAttribute("x2", x(index));
      dots.forEach((dot, i) => {
        dot.setAttribute("cx", x(index));
        dot.setAttribute("cy", y(trace.series[keys[i]][index]));
      });
    };
  }

  let plots = [];
  function refresh() {
    const n = Number(cursor.value);
    const ms = (trace.startMs + n / trace.samplesPerMs).toFixed(1);
    cursor.setAttribute("aria-valuetext", ms + " milliseconds from fault");
    find("reading-t").textContent = (Number(ms) > 0 ? "+" : "") + ms + " ms";
    find("reading-v").textContent = trace.series.voltage[n].toFixed(3) + " pu";
    find("reading-ekf").textContent = trace.series.EKF_Freq[n].toFixed(2);
    find("reading-zc").textContent = trace.series.ZeroCrossing[n].toFixed(2);
    find("reading-ref").textContent = trace.series.reference[n].toFixed(2);
    plots.forEach(render => render(n));
  }
  if (trace && window.ResizeObserver) {
    plots = [
      chart("voltage", ["voltage"], [-1.12, 1.12], [-1, 0, 1], "Voltage in per unit during the phase jump"),
      chart("frequency", ["ZeroCrossing", "EKF_Freq", "reference"], [54, 74], [55, 60, 65, 70], "Estimated and reference frequency in hertz")
    ];
    cursor.addEventListener("input", refresh);
    refresh();
    find("plots").hidden = false;
    find("static-chart").hidden = true;
  }

  const windows = trace?.meanRmse;
  const switches = document.querySelectorAll(".ofb-switch button");
  const results = document.querySelector(".ofb-results");
  if (windows) document.querySelector(".ofb-switch").hidden = results.hidden = false;
  function compare(index) {
    switches.forEach((button, i) => button.setAttribute("aria-pressed", String(i === index)));
    const scores = windows[index];
    results.querySelectorAll("strong").forEach((item, i) => {
      item.textContent = scores[i].toFixed(3) + " Hz";
      results.querySelectorAll("i")[i].style.width = 100 * scores[i] / Math.max(...scores) + "%";
    });
  }
  switches.forEach((button, index) => button.addEventListener("click", () => compare(index)));
  if (windows) compare(1);
  if (window.IntersectionObserver && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const observer = new IntersectionObserver(entries => {
      for (const entry of entries) {
        if (!entry.isIntersecting) continue;
        entry.target.classList.add("ofb-show");
        observer.unobserve(entry.target);
      }
    });
    document.querySelectorAll(".ofb-pair > div, .ofb-reproduce > div").forEach(node => observer.observe(node));
  }
  if (navigator.clipboard) {
    const copy = find("copy");
    copy.hidden = false;
    copy.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(find("commands").textContent);
        copy.textContent = "Copied";
      } catch {
        const range = document.createRange();
        range.selectNodeContents(find("commands"));
        window.getSelection().removeAllRanges();
        window.getSelection().addRange(range);
        copy.textContent = "Selected for copying";
      }
      setTimeout(() => { copy.textContent = "Copy commands"; }, 2000);
    });
  }
})();
