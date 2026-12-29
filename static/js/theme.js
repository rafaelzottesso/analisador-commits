(function () {
  "use strict";

  const CHAVE = "analisador-commits:tema";
  const raiz = document.documentElement;

  function temaPreferido() {
    const salvo = localStorage.getItem(CHAVE);
    if (salvo === "light" || salvo === "dark") return salvo;
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  function aplicar(tema) {
    raiz.dataset.tema = tema;
    const botao = document.getElementById("botao-tema");
    if (botao) botao.setAttribute("aria-label", tema === "dark" ? "Usar tema claro" : "Usar tema escuro");
  }

  aplicar(temaPreferido());

  // Só com esta classe o CSS esconde o que vai surgir na rolagem: sem JavaScript,
  // ou com movimento reduzido, tudo já aparece no lugar.
  const semMovimento = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (!semMovimento && "IntersectionObserver" in window) raiz.classList.add("anima");

  window.addEventListener("DOMContentLoaded", () => {
    aplicar(raiz.dataset.tema);
    document.getElementById("botao-tema")?.addEventListener("click", () => {
      const proximo = raiz.dataset.tema === "dark" ? "light" : "dark";
      aplicar(proximo);
      localStorage.setItem(CHAVE, proximo);
    });
  });

  // O papel é sempre claro: o tema escuro gastaria tinta e perderia contraste.
  let temaAntes = null;
  window.addEventListener("beforeprint", () => {
    raiz.classList.remove("anima");
    temaAntes = raiz.dataset.tema;
    aplicar("light");
  });
  window.addEventListener("afterprint", () => temaAntes && aplicar(temaAntes));
})();
