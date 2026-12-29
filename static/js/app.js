(function () {
  "use strict";

  const porId = (id) => document.getElementById(id);

  function initFormulario() {
    const form = porId("form-analise");
    if (!form) return;
    const botao = porId("botao-analisar");
    const estado = porId("estado-carga");
    const ocupado = (sim) => {
      estado.hidden = !sim;
      botao.disabled = sim;
    };
    form.addEventListener("submit", () => {
      // Datas vazias não precisam aparecer no endereço do relatório.
      form.querySelectorAll('input[type="date"]').forEach((campo) => {
        campo.disabled = !campo.value;
      });
      ocupado(true);
    });
    // "Voltar" pode restaurar a página do cache, ainda no estado de carregamento.
    window.addEventListener("pageshow", () => {
      ocupado(false);
      form.querySelectorAll('input[type="date"]').forEach((campo) => {
        campo.disabled = false;
      });
    });
  }

  // Cada bloco surge uma vez, quando entra na tela (mesma ideia do AOS, sem dependência).
  function initMovimento() {
    if (!document.documentElement.classList.contains("anima")) return;
    document.querySelectorAll(".diario tr").forEach((linha) => {
      [...linha.cells].forEach((celula, coluna) => {
        if (/\bn[1-4]\b/.test(celula.className)) celula.style.setProperty("--ordem", coluna);
      });
    });
    document.querySelectorAll(".barras tbody, .pontos, .passos").forEach((lista) => {
      [...lista.children].forEach((item, i) => item.style.setProperty("--ordem", Math.min(i, 12)));
    });
    const observador = new IntersectionObserver(
      (entradas) =>
        entradas.forEach(({ isIntersecting, boundingClientRect, target }) => {
          // O que ficou acima da tela (âncora, recarga no meio) também conta como visto.
          if (!isIntersecting && boundingClientRect.top > 0) return;
          target.classList.add("visto");
          observador.unobserve(target);
        }),
      { rootMargin: "0px 0px -12% 0px" }
    );
    document
      .querySelectorAll("[data-surge], .corpo > section > h2, .diario, .barras, .pontos")
      .forEach((alvo) => observador.observe(alvo));
  }

  function initAtalhoFormulario() {
    document.querySelector("[data-foco]")?.addEventListener("click", (evento) => {
      evento.preventDefault();
      window.scrollTo({ top: 0 });
      porId(evento.currentTarget.dataset.foco).focus({ preventScroll: true });
    });
  }

  function initNavegacao() {
    const nav = porId("nav-secoes");
    if (!nav) return;
    const pares = [...nav.querySelectorAll("a")].map((link) => [
      link,
      document.querySelector(link.getAttribute("href")),
    ]);
    let atual = null;
    const atualizar = () => {
      const noFim = innerHeight + scrollY >= document.documentElement.scrollHeight - 2;
      const visiveis = pares.filter(([, secao]) => secao.getBoundingClientRect().top <= 140);
      const [link] = noFim ? pares.at(-1) : visiveis.at(-1) || (nav.dataset.inicio === undefined ? pares[0] : [null]);
      if (link === atual) return;
      atual?.removeAttribute("aria-current");
      atual = link;
      if (!link) return;
      link.setAttribute("aria-current", "location");
      nav.scrollLeft = link.offsetLeft - nav.offsetLeft - nav.clientWidth / 2 + link.offsetWidth / 2;
    };
    window.addEventListener("scroll", () => requestAnimationFrame(atualizar), { passive: true });
    atualizar();
  }

  function initBusca() {
    const campo = porId("busca-autor");
    if (!campo) return;
    const linhas = [...porId("tabela-autores-corpo").rows];
    const normalizar = (texto) =>
      texto.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase();
    const textos = linhas.map((linha) => normalizar(linha.cells[0].textContent));
    campo.addEventListener("input", () => {
      const termo = normalizar(campo.value.trim());
      let visiveis = 0;
      linhas.forEach((linha, i) => {
        linha.hidden = !textos[i].includes(termo);
        if (!linha.hidden) visiveis += 1;
      });
      porId("resultado-busca").textContent = `${visiveis} de ${linhas.length} autores`;
    });
  }

  const COLUNAS = {
    relatorio: [
      ["Autor", "name"], ["E-mails", (a) => a.emails.join(", ")], ["Commits", "commit_count"],
      ["Participação (%)", "commit_pct"], ["Linhas adicionadas", "insertions"],
      ["Linhas removidas", "deletions"], ["Primeiro commit", (a) => a.first_commit_at.slice(0, 10)],
      ["Último commit", (a) => a.last_commit_at.slice(0, 10)],
      ["Coautor em", "coauthored_commit_count"],
      ["Participação baixa", (a) => (a.low_participation ? "sim" : "não")],
    ],
    comparativo: [
      ["Autor", "name"], ["E-mail", "email"], ["Commits F1", "commits_p1"], ["Commits F2", "commits_p2"],
      ["Variação", "commit_delta"], ["Linhas adicionadas F1", "insertions_p1"],
      ["Linhas removidas F1", "deletions_p1"], ["Linhas adicionadas F2", "insertions_p2"],
      ["Linhas removidas F2", "deletions_p2"], ["Coautor F1", "coauthored_p1"],
      ["Coautor F2", "coauthored_p2"], ["Evolução", "status_label"],
    ],
  };

  function celulaCsv(valor) {
    if (typeof valor === "number") return String(valor).replace(".", ",");
    // Nome de autor é texto de terceiros: o apóstrofo impede que a planilha o
    // execute como fórmula.
    const texto = /^[=+\-@\t\r]/.test(valor) ? `'${valor}` : String(valor);
    return `"${texto.replaceAll('"', '""')}"`;
  }

  function initCsv() {
    const botao = porId("btn-csv");
    if (!botao) return;
    botao.addEventListener("click", () => {
      const autores = JSON.parse(porId("dados-autores").textContent);
      const colunas = COLUNAS[botao.dataset.tipo];
      const linhas = autores.map((autor) =>
        colunas.map(([, campo]) => celulaCsv(typeof campo === "function" ? campo(autor) : autor[campo]))
      );
      const cabecalho = colunas.map(([titulo]) => celulaCsv(titulo));
      // BOM e ponto e vírgula: o Excel em português abre com acentos e colunas certas.
      const csv = "\ufeff" + [cabecalho, ...linhas].map((l) => l.join(";")).join("\r\n");
      const link = document.createElement("a");
      link.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
      link.download = `${botao.dataset.arquivo}-autores.csv`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    });
  }

  function initAcoes() {
    porId("btn-imprimir")?.addEventListener("click", () => window.print());
    const copiar = porId("btn-copiar-link");
    if (!copiar) return;
    // Sem parâmetros no endereço (envio por POST) não há link que reabra o relatório.
    if (!location.search) {
      copiar.hidden = true;
      return;
    }
    const texto = copiar.querySelector("span");
    const rotulo = texto.textContent;
    copiar.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(location.origin + location.pathname + location.search);
        texto.textContent = "Link copiado";
      } catch {
        texto.textContent = "Copie pela barra de endereço";
      }
      setTimeout(() => (texto.textContent = rotulo), 2500);
    });
  }

  initFormulario();
  initMovimento();
  initAtalhoFormulario();
  initNavegacao();
  initBusca();
  initCsv();
  initAcoes();
})();
