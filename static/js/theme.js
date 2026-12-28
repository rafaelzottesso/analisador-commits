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
    if (botao) botao.textContent = tema === "dark" ? "Tema claro" : "Tema escuro";
  }

  aplicar(temaPreferido());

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
    temaAntes = raiz.dataset.tema;
    aplicar("light");
  });
  window.addEventListener("afterprint", () => temaAntes && aplicar(temaAntes));
})();
