// Actualiza el resultado en vivo. Cada etapa queda visible al menos un momento:
// un envío real dura milisegundos y, si no, no se alcanzaría a ver.
const MIN_VISIBLE = 1200;
const main = document.querySelector("main");
const phaseOf = (node) => node.querySelector("[data-phase]")?.dataset.phase;
const finished = (phase) => phase === "done" || phase === "none" || !phase;
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Lo que la persona abrió o cerró se conserva cuando llega una actualización
const chosen = new Map();
main.addEventListener("click", (event) => {
  const details = event.target.closest("summary")?.parentElement;
  if (details) chosen.set(details.dataset.id, !details.open); // el clic aún no lo cambia
});
function keepChoices(node) {
  for (const details of node.querySelectorAll("details")) {
    if (chosen.has(details.dataset.id)) details.open = chosen.get(details.dataset.id);
  }
}

const pending = []; // una captura por etapa: de las repetidas basta la última
let shown = phaseOf(main);
let since = performance.now();

function show() {
  const next = pending[0];
  if (!next) return;
  keepChoices(next);
  const phase = phaseOf(next);
  if (phase !== shown) {
    if (performance.now() - since < MIN_VISIBLE) return;
    since = performance.now();
    shown = phase;
    main.replaceChildren(...next.cloneNode(true).childNodes);
  } else if (next.innerHTML !== main.innerHTML) {
    // Misma etapa: se cambia todo menos el sobre, para no reiniciar su animación
    const route = main.querySelector(".route");
    const fresh = next.cloneNode(true);
    const panel = main.querySelector("[data-phase]");
    const newPanel = fresh.querySelector("[data-phase]");
    [...panel.children].forEach((child) => child !== route && child.remove());
    [...newPanel.children].slice(1).forEach((child) => panel.append(child));
    while (panel.nextSibling) panel.nextSibling.remove();
    while (newPanel.nextSibling) main.append(newPanel.nextSibling);
  }
  pending.shift();
}

let last = shown;
while (!finished(shown)) {
  if (!finished(last)) {
    try {
      const response = await fetch(location.href);
      const page = new DOMParser().parseFromString(await response.text(), "text/html").querySelector("main");
      last = phaseOf(page);
      if (pending.length && phaseOf(pending.at(-1)) === last) pending.pop();
      pending.push(page);
    } catch {
      // sin conexión por un momento: se intenta de nuevo
    }
  }
  show();
  await wait(shown === "scheduled" ? 1000 : 200);
}
