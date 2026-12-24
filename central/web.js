// Aplica los filtros al cambiarlos, sin recargar la página ni perder el foco.
// Sin JavaScript, el formulario funciona con el botón Buscar.
const form = document.querySelector("form");
let request;
let timer;

async function apply() {
  request?.abort(); // solo importa la última búsqueda
  request = new AbortController();
  const url = "/?" + new URLSearchParams(new FormData(form));
  try {
    const response = await fetch(url, { signal: request.signal });
    if (!response.ok) return;
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    for (const id of ["count", "results"]) {
      document.getElementById(id).replaceWith(page.getElementById(id));
    }
    history.replaceState(null, "", url); // para copiar el enlace o recargar
  } catch (error) {
    if (error.name !== "AbortError") form.submit();
  }
}

form.addEventListener("input", (event) => {
  clearTimeout(timer);
  if (event.target.name === "company") form.elements.person.value = ""; // las personas son de cada empresa
  timer = setTimeout(apply, event.target.name === "person" ? 250 : 0); // espera a que termine de escribir
});
form.addEventListener("submit", (event) => {
  event.preventDefault();
  clearTimeout(timer);
  apply();
});
