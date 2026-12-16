// Projection of balanced unit phasors over a fixed 20 ms interval.
(() => {
  const control = document.querySelector(".phase-picker");
  const waves = document.querySelectorAll(".phase-wave");
  const period = document.querySelector("#cycle");
  if (!control || waves.length !== 3 || !period) return;
  const buttons = control.querySelectorAll("button");
  function select(hz) {
    for (const button of buttons) {
      button.setAttribute("aria-pressed", String(parseInt(button.textContent, 10) === hz));
    }
    waves.forEach((wave, k) => {
      const phase = (37 - 120 * k) * Math.PI / 180;
      const points = Array.from({length: 241}, (_, i) => {
        const angle = phase + 2 * Math.PI * hz * 0.020 * i / 240;
        return (i ? "L" : "M") + (345 + 390 * i / 240) + " " + (192 - 129 * Math.sin(angle)).toFixed(2);
      });
      wave.setAttribute("d", points.join(" "));
    });
    period.textContent = (1000 / hz).toFixed(2) + " ms per cycle";
  }
  buttons.forEach(button => button.addEventListener("click", () => select(parseInt(button.textContent, 10))));
  control.hidden = false;
})();
