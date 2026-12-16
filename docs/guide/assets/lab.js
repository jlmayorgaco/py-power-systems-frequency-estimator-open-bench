/* The embedded module is built from native/phase.wat by scripts/build_wasm.py. */
(function () {
  "use strict";
  const KERNEL_B64 = "AGFzbQEAAAABFwNgAnx8AXxgAXwBf2AHf3x8fHx8fAF8AwQDAAECBwwBCGVzdGltYXRlAAIK6gIDJQEBfCABIAChIQIgAiACRAAAAAAAgHZAo55EAAAAAACAdkCioQsPACAAmUQAAAAAAIBmQGULsQIBBXwgARABRSACEAFFciADEAFFIAQQAUVyIAUQAUUgBhABRXJycgRARAAAAAAAAPh/DwsgASACEAAhByACIAMQACEIIAMgBBAAIQkgBCAFEAAhCiAFIAYQACELIAeZRAAAAAAAgGZAYSAImUQAAAAAAIBmQGFyIAmZRAAAAAAAgGZAYSAKmUQAAAAAAIBmQGEgC5lEAAAAAACAZkBhcnJyBEBEAAAAAAAA+H8PCyAARQRARAAAAAAAAElAIAlEzczMzMzMHECjoA8LIABBAUcEQEQAAAAAAAD4fw8LRAAAAAAAAElAIAdEAAAAAAAAAECiIAhEAAAAAAAAFECioCAJRAAAAAAAABhAoiAKRAAAAAAAABRAoiALRAAAAAAAAABAoqCgoEQAAAAAAABiQKOgCw==";

  async function instantiateKernel() {
    if (typeof globalThis.WebAssembly !== "object") throw new Error("WebAssembly is unavailable");
    const bytes = Uint8Array.from(atob(KERNEL_B64), c => c.charCodeAt(0));
    const { instance } = await WebAssembly.instantiate(bytes);
    if (typeof instance.exports.estimate !== "function") throw new Error("Invalid kernel");
    return instance.exports;
  }

  function wrap(degrees) {
    return ((degrees + 180) % 360 + 360) % 360 - 180;
  }

  function syntheticAngles(frequency, ramp, perturb) {
    if (!Number.isFinite(frequency) || frequency < 45 || frequency > 55 ||
        !Number.isFinite(ramp) || ramp < -2 || ramp > 2) {
      throw new RangeError("Frequency or ramp is outside the supported range");
    }
    const offsets = perturb ? [0, 0.03, -0.02, 0.04, -0.03, 0] : [0, 0, 0, 0, 0, 0];
    return offsets.map((offset, i) => {
      const t = (i - 2.5) * 0.02;
      return wrap(360 * ((frequency - 50) * t + 0.5 * ramp * t * t) + offset);
    });
  }

  function estimate(kernel, angles, method) {
    if (!Array.isArray(angles) || angles.length !== 6 ||
        !angles.every(a => Number.isFinite(a) && Math.abs(a) <= 180) ||
        (method !== 0 && method !== 1)) throw new RangeError("Invalid phase input");
    const value = kernel.estimate(method, ...angles);
    if (!Number.isFinite(value)) throw new RangeError("Ambiguous phase increment");
    return value;
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { instantiateKernel, syntheticAngles, estimate };
  }
  if (typeof document === "undefined") return;

  const lab = document.querySelector("#phase-lab");
  if (!lab) return;
  const find = selector => lab.querySelector(selector);
  const frequency = find("#lab-frequency");
  const ramp = find("#lab-ramp");
  const perturb = find("#lab-perturb");
  const status = find("#lab-status");
  const controls = find("#lab-controls");

  function draw(angles) {
    const unwrapped = [angles[0]];
    for (let i = 1; i < angles.length; i++) {
      unwrapped.push(unwrapped[i - 1] + wrap(angles[i] - angles[i - 1]));
    }
    const low = Math.min(...unwrapped), high = Math.max(...unwrapped);
    const span = Math.max(high - low, 1);
    const points = unwrapped.map((value, i) => [30 + i * 108, 150 - (value - low) * 120 / span]);
    find("#lab-phase-line").setAttribute("points", points.map(p => p.join(",")).join(" "));
    const markers = find("#lab-phase-points");
    markers.replaceChildren();
    for (const [x, y] of points) {
      const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      circle.setAttribute("cx", x); circle.setAttribute("cy", y); circle.setAttribute("r", "5");
      markers.appendChild(circle);
    }
    find("#lab-phase-range").textContent = `${low.toFixed(2)}° to ${high.toFixed(2)}°`;
  }

  instantiateKernel().then(kernel => {
    function render() {
      try {
        const f = Number(frequency.value), r = Number(ramp.value);
        const angles = syntheticAngles(f, r, perturb.checked);
        const increment = estimate(kernel, angles, 0), slope = estimate(kernel, angles, 1);
        find("#lab-frequency-value").textContent = `${f.toFixed(1)} Hz`;
        find("#lab-ramp-value").textContent = `${r.toFixed(1)} Hz/s`;
        find("#lab-reference").textContent = `${f.toFixed(3)} Hz`;
        find("#lab-increment").textContent = `${increment.toFixed(3)} Hz`;
        find("#lab-slope").textContent = `${slope.toFixed(3)} Hz`;
        draw(angles);
        status.textContent = "WebAssembly is running locally.";
      } catch (error) {
        status.textContent = `Calculation unavailable. ${error.message}`;
      }
    }
    controls.disabled = false;
    controls.addEventListener("input", render);
    render();
  }).catch(() => {
    status.textContent = "WebAssembly could not start. The static example below remains available.";
  });
})();
