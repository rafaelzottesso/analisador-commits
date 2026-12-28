"""Agregações do relatório a partir da lista de Commit já enriquecida."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

import config
from models.commit import (
    AttentionFlag,
    AuthorCount,
    AuthorEvolution,
    AuthorStats,
    AuthorTypeRow,
    Commit,
    CommitGrid,
    CommitSizeBucket,
    CommitTypeStats,
    ComparisonReportData,
    ExtensionStats,
    FileAuthorCross,
    FileHotspotStats,
    FileStats,
    GridColumn,
    GridGroup,
    GridRow,
    HeatmapData,
    PhaseSummary,
    RecentActivityData,
    RecentAuthorActivity,
    RecentMessage,
    ReportData,
    ScopeCount,
    SummaryStats,
    TimelineData,
    TimelinePoint,
    TypeComparison,
    TypeCount,
)
from services.errors import EmptyRepositoryError
from services.formatting import format_number


TIPO_NAO_PADRONIZADO = "não padronizado"
TIPO_MERGE = "merge"
MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
DIAS_SEMANA = [
    "Segunda",
    "Terça",
    "Quarta",
    "Quinta",
    "Sexta",
    "Sábado",
    "Domingo",
]
NOTA_FUSO = (
    "Os horários e as datas seguem o fuso registrado em cada commit, "
    "não um fuso fixo (por exemplo America/Sao_Paulo)."
)
_PONTUACAO_RE = re.compile(r"[^\w\s]", re.UNICODE)


def build_report(
    commits: list[Commit],
    repo_url: str,
    analysis_limited: bool = False,
) -> ReportData:
    if not commits:
        raise ValueError("build_report exige ao menos um commit")

    autores = _autores(commits)
    return ReportData(
        summary=_resumo(commits, analysis_limited),
        authors=autores,
        commit_grid=_diario(commits, autores),
        recent_activity=_atividade_recente(commits),
        commit_types=_tipos(commits, autores),
        timeline=_linha_do_tempo(commits),
        commit_size_buckets=_tamanho_commits(commits),
        time_heatmap=_heatmap(commits),
        file_hotspots=_hotspots(commits),
        attention_flags=_pontos_de_atencao(commits, autores),
        repo_url=repo_url,
        generated_at=datetime.now(timezone(timedelta(hours=-3))),
    )


FUSO_SP = timezone(timedelta(hours=-3))


def _normalizar_dt(dt: datetime) -> datetime:
    """Garante que a data seja timezone-aware no fuso de São Paulo (UTC-3)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc).astimezone(FUSO_SP)
    return dt.astimezone(FUSO_SP)


def filter_commits_until(commits: list[Commit], cutoff: datetime) -> list[Commit]:
    """Filtra commits realizados até o instante de corte (inclusive)."""
    cutoff_norm = _normalizar_dt(cutoff)
    return [c for c in commits if _normalizar_dt(c.committed_at) <= cutoff_norm]


def split_commits_by_phases(
    commits: list[Commit],
    cutoff_1: datetime,
    cutoff_2: datetime,
) -> tuple[list[Commit], list[Commit], list[Commit]]:
    """Separa os commits em Fase 1, Fase 2 e atrasados (após a Data 2)."""
    c1_norm = _normalizar_dt(cutoff_1)
    c2_norm = _normalizar_dt(cutoff_2)

    fase_1: list[Commit] = []
    fase_2: list[Commit] = []
    atrasados: list[Commit] = []

    for commit in commits:
        dt = _normalizar_dt(commit.committed_at)
        if dt <= c1_norm:
            fase_1.append(commit)
        elif dt <= c2_norm:
            fase_2.append(commit)
        else:
            atrasados.append(commit)

    return fase_1, fase_2, atrasados


def build_comparison_report(
    commits_p1: list[Commit],
    commits_p2: list[Commit],
    commits_after: list[Commit],
    repo_url: str,
    date_1: datetime,
    date_2: datetime,
    analysis_limited: bool = False,
) -> ComparisonReportData:
    """Gera o relatório comparativo de evolução entre duas entregas."""
    if not commits_p1 and not commits_p2 and not commits_after:
        raise EmptyRepositoryError("Nenhum commit encontrado no repositório.")

    p1_summary = _resumo_fase("Fase 1 (Entrega 1)", commits_p1, date_1)
    p2_summary = _resumo_fase("Fase 2 (Entrega 2)", commits_p2, date_2)
    authors_evol = _evolucao_autores(commits_p1, commits_p2, date_2)
    types_comp = _comparar_tipos(commits_p1, commits_p2)
    todos = commits_p1 + commits_p2 + commits_after
    insights = _gerar_insights_comparacao(
        p1_summary, p2_summary, authors_evol, len(commits_after)
    )

    return ComparisonReportData(
        repo_url=repo_url,
        generated_at=datetime.now(FUSO_SP),
        date_1=date_1,
        date_2=date_2,
        phase_1=p1_summary,
        phase_2=p2_summary,
        authors=authors_evol,
        types_comparison=types_comp,
        commits_after_deadline=len(commits_after),
        insights=insights,
        commit_grid=_diario(
            todos, _autores(todos), {"Entrega 1": date_1.date(), "Entrega 2": date_2.date()}
        ),
        analysis_limited=analysis_limited,
        max_commits_limit=config.MAX_COMMITS if analysis_limited else None,
    )


def _resumo_fase(label: str, commits: list[Commit], end_date: datetime) -> PhaseSummary:
    total_commits = len(commits)
    if total_commits == 0:
        return PhaseSummary(
            label=label,
            start_date=None,
            end_date=end_date,
            total_commits=0,
            total_authors=0,
            total_insertions=0,
            total_deletions=0,
            conventional_pct=0.0,
            commits_with_coauthors=0,
            last_window_pct=0.0,
            top_types=[],
        )

    start_date = min(c.committed_at for c in commits)
    total_authors = len({c.author_email for c in commits})
    total_insertions = sum(ins for c in commits for ins, _ in [_linhas(c)])
    total_deletions = sum(dels for c in commits for _, dels in [_linhas(c)])
    conventional_pct = _aderencia(commits)
    commits_with_coauthors = sum(1 for c in commits if c.co_authors)

    limite_48h = end_date - timedelta(hours=48)
    commits_48h = sum(
        1 for c in commits if _normalizar_dt(c.committed_at) >= limite_48h
    )
    last_window_pct = _percentual(commits_48h, total_commits)

    contagem_tipos = Counter(_tipo(c) for c in commits)
    top_types = [
        TypeCount(
            commit_type=tipo,
            count=qtd,
            percentage=_percentual(qtd, total_commits),
        )
        for tipo, qtd in contagem_tipos.most_common()
    ]

    return PhaseSummary(
        label=label,
        start_date=start_date,
        end_date=end_date,
        total_commits=total_commits,
        total_authors=total_authors,
        total_insertions=total_insertions,
        total_deletions=total_deletions,
        conventional_pct=conventional_pct,
        commits_with_coauthors=commits_with_coauthors,
        last_window_pct=last_window_pct,
        top_types=top_types,
    )


def _evolucao_autores(
    commits_p1: list[Commit],
    commits_p2: list[Commit],
    cutoff_2: datetime,
) -> list[AuthorEvolution]:
    emails_todos: set[str] = set()
    nome_por_email: dict[str, str] = {}

    for c in commits_p1 + commits_p2:
        emails_todos.add(c.author_email)
        nome_por_email[c.author_email] = c.author_name

    autores: list[AuthorEvolution] = []
    for email in emails_todos:
        nome = nome_por_email[email]
        p1 = [c for c in commits_p1 if c.author_email == email]
        p2 = [c for c in commits_p2 if c.author_email == email]

        c_p1 = len(p1)
        c_p2 = len(p2)
        delta = c_p2 - c_p1
        delta_pct = round(100.0 * delta / c_p1, 1) if c_p1 > 0 else None

        ins_p1 = sum(ins for c in p1 for ins, _ in [_linhas(c)])
        del_p1 = sum(dels for c in p1 for _, dels in [_linhas(c)])
        ins_p2 = sum(ins for c in p2 for ins, _ in [_linhas(c)])
        del_p2 = sum(dels for c in p2 for _, dels in [_linhas(c)])

        co_p1 = sum(
            1 for c in commits_p1 if any(co.email == email for co in c.co_authors)
        )
        co_p2 = sum(
            1 for c in commits_p2 if any(co.email == email for co in c.co_authors)
        )

        if c_p1 == 0 and c_p2 > 0:
            status_label = "Iniciou na Fase 2"
            status_badge = "info"
        elif c_p1 > 0 and c_p2 == 0:
            status_label = "Inativo na Fase 2"
            status_badge = "danger"
        elif c_p2 > c_p1:
            status_label = "Aumentou ritmo"
            status_badge = "success"
        elif c_p2 < c_p1:
            status_label = "Diminuiu ritmo"
            status_badge = "warning"
        else:
            status_label = "Estável"
            status_badge = "secondary"

        alert_cramming = False
        if c_p2 >= 2:
            limite_24h = cutoff_2 - timedelta(hours=24)
            commits_24h = sum(1 for c in p2 if _normalizar_dt(c.committed_at) >= limite_24h)
            if (commits_24h / c_p2) >= 0.8:
                alert_cramming = True

        alert_massive = False
        if c_p2 == 1 and (ins_p2 + del_p2) >= 500:
            alert_massive = True

        autores.append(
            AuthorEvolution(
                name=nome,
                email=email,
                commits_p1=c_p1,
                commits_p2=c_p2,
                commit_delta=delta,
                commit_delta_pct=delta_pct,
                insertions_p1=ins_p1,
                deletions_p1=del_p1,
                insertions_p2=ins_p2,
                deletions_p2=del_p2,
                coauthored_p1=co_p1,
                coauthored_p2=co_p2,
                status_label=status_label,
                status_badge=status_badge,
                alert_cramming=alert_cramming,
                alert_massive_commit=alert_massive,
            )
        )

    autores.sort(key=lambda a: (a.commits_p2 + a.commits_p1, a.commits_p2), reverse=True)
    return autores


def _comparar_tipos(
    commits_p1: list[Commit], commits_p2: list[Commit]
) -> list[TypeComparison]:
    t1 = Counter(_tipo(c) for c in commits_p1)
    t2 = Counter(_tipo(c) for c in commits_p2)
    tot1 = len(commits_p1)
    tot2 = len(commits_p2)

    todos_tipos = sorted(
        set(t1.keys()) | set(t2.keys()),
        key=lambda tp: (t1[tp] + t2[tp]),
        reverse=True,
    )
    resultado: list[TypeComparison] = []
    for tipo in todos_tipos:
        c1 = t1[tipo]
        c2 = t2[tipo]
        resultado.append(
            TypeComparison(
                commit_type=tipo,
                count_p1=c1,
                count_p2=c2,
                pct_p1=_percentual(c1, tot1) if tot1 else 0.0,
                pct_p2=_percentual(c2, tot2) if tot2 else 0.0,
            )
        )
    return resultado


def _gerar_insights_comparacao(
    phase_1: PhaseSummary,
    phase_2: PhaseSummary,
    authors: list[AuthorEvolution],
    commits_after: int,
) -> list[str]:
    insights: list[str] = []

    inativos = [a.name for a in authors if a.commits_p1 > 0 and a.commits_p2 == 0]
    if inativos:
        nomes = ", ".join(inativos[:3])
        if len(inativos) > 3:
            nomes += f" e mais {len(inativos) - 3}"
        insights.append(
            f"{format_number(len(inativos))} autor(es) atuaram na Fase 1 mas não realizaram nenhum commit na Fase 2: {nomes}."
        )

    novos = [a.name for a in authors if a.commits_p1 == 0 and a.commits_p2 > 0]
    if novos:
        nomes = ", ".join(novos[:3])
        if len(novos) > 3:
            nomes += f" e mais {len(novos) - 3}"
        insights.append(
            f"{format_number(len(novos))} autor(es) começaram a commitar apenas na Fase 2: {nomes}."
        )

    crammers = [a.name for a in authors if a.alert_cramming]
    if crammers:
        nomes = ", ".join(crammers[:3])
        insights.append(
            f"Concentração de véspera: {nomes} realizou(ram) mais de 80% dos seus commits da Fase 2 nas últimas 24 horas antes do prazo."
        )

    massives = [a.name for a in authors if a.alert_massive_commit]
    if massives:
        nomes = ", ".join(massives[:3])
        insights.append(
            f"Commit massivo isolado: {nomes} realizou um único commit na Fase 2 com mais de 500 linhas alteradas."
        )

    if phase_1.total_commits > 0 and phase_2.total_commits > 0:
        diff_cc = phase_2.conventional_pct - phase_1.conventional_pct
        if diff_cc >= 10:
            insights.append(
                f"Evolução de padronização: a aderência ao Conventional Commits saltou de {format_number(phase_1.conventional_pct)}% na Fase 1 para {format_number(phase_2.conventional_pct)}% na Fase 2 (+{format_number(round(diff_cc, 1))}%)."
            )
        elif diff_cc <= -15:
            insights.append(
                f"Queda na padronização: a aderência ao Conventional Commits caiu de {format_number(phase_1.conventional_pct)}% na Fase 1 para {format_number(phase_2.conventional_pct)}% na Fase 2 ({format_number(round(diff_cc, 1))}%)."
            )

    if commits_after > 0:
        insights.append(
            f"Entregas fora do prazo: foram registrados {format_number(commits_after)} commit(s) após a data limite da Entrega 2."
        )

    if phase_2.total_commits == 0:
        insights.append("Nenhum commit foi registrado no período da Fase 2.")

    return insights




def _tipo(commit: Commit) -> str:
    if commit.is_conventional and commit.cc_type:
        return commit.cc_type
    if commit.is_merge:
        return TIPO_MERGE
    return TIPO_NAO_PADRONIZADO


def _linhas(commit: Commit) -> tuple[int, int]:
    insercoes = sum(arquivo.insertions for arquivo in commit.files_changed)
    remocoes = sum(arquivo.deletions for arquivo in commit.files_changed)
    return insercoes, remocoes


def _percentual(parte: int, total: int) -> float:
    if total <= 0:
        return 0.0
    return round(100.0 * parte / total, 1)


def _aderencia(commits: list[Commit]) -> float:
    """% de Conventional Commits, sem contar merges: a mensagem deles é automática."""
    diretos = [commit for commit in commits if not commit.is_merge]
    return _percentual(sum(1 for c in diretos if c.is_conventional), len(diretos))


def _janela_final(commits: list[Commit], horas: int) -> list[Commit]:
    """Commits dentro das últimas `horas` a partir do commit mais recente."""
    fim = max(commit.committed_at for commit in commits)
    limite = fim - timedelta(hours=horas)
    return [commit for commit in commits if commit.committed_at >= limite]


def _resumo(commits: list[Commit], limitado: bool) -> SummaryStats:
    emails = {commit.author_email for commit in commits}
    insercoes = remocoes = 0
    merges = 0
    com_coautoria = 0
    for commit in commits:
        ins, dele = _linhas(commit)
        insercoes += ins
        remocoes += dele
        if commit.is_merge:
            merges += 1
        if commit.co_authors:
            com_coautoria += 1

    datas = [commit.committed_at for commit in commits]
    janela = _janela_final(commits, config.LAST_WINDOW_HOURS)
    return SummaryStats(
        total_commits=len(commits),
        total_authors=len(emails),
        period_start=min(datas),
        period_end=max(datas),
        total_insertions=insercoes,
        total_deletions=remocoes,
        conventional_adherence_pct=_aderencia(commits),
        merge_commits=merges,
        direct_commits=len(commits) - merges,
        analysis_limited=limitado,
        max_commits_limit=config.MAX_COMMITS if limitado else None,
        commits_with_coauthors=com_coautoria,
        last_window_commits=len(janela),
        last_window_pct=_percentual(len(janela), len(commits)),
        last_window_hours=config.LAST_WINDOW_HOURS,
    )


def _autores(commits: list[Commit]) -> list[AuthorStats]:
    por_email: dict[str, list[Commit]] = defaultdict(list)
    for commit in commits:
        por_email[commit.author_email].append(commit)

    coautoria_count: Counter[str] = Counter()
    for commit in commits:
        for coautor in commit.co_authors:
            coautoria_count[coautor.email] += 1

    total = len(commits)
    n_autores = len(por_email)
    limiar = config.participation_threshold_pct(n_autores)
    resultado: list[AuthorStats] = []

    for email, grupo in por_email.items():
        nomes = Counter(commit.author_name for commit in grupo)
        nome = nomes.most_common(1)[0][0]
        insercoes = remocoes = 0
        tipos: Counter[str] = Counter()
        for commit in grupo:
            ins, dele = _linhas(commit)
            insercoes += ins
            remocoes += dele
            tipos[_tipo(commit)] += 1
        datas = [commit.committed_at for commit in grupo]
        pct = _percentual(len(grupo), total)
        resultado.append(
            AuthorStats(
                email=email,
                name=nome,
                commit_count=len(grupo),
                commit_pct=pct,
                insertions=insercoes,
                deletions=remocoes,
                total_changed=insercoes + remocoes,
                first_commit_at=min(datas),
                last_commit_at=max(datas),
                top_commit_types=[
                    TypeCount(commit_type=tipo, count=qtd, percentage=_percentual(qtd, len(grupo)))
                    for tipo, qtd in tipos.most_common()
                ],
                low_participation=pct < limiar,
                coauthored_commit_count=coautoria_count.get(email, 0),
                emails=sorted({c.original_email or c.author_email for c in grupo}),
            )
        )

    resultado.sort(key=lambda autor: autor.commit_count, reverse=True)
    return resultado


def _unidade_do_diario(inicio: date, fim: date) -> str:
    """Menor unidade de tempo que cabe na largura do relatório."""
    dias = (fim - inicio).days + 1
    if dias <= config.GRID_MAX_COLUMNS:
        return "dia"
    if dias / 7 <= config.GRID_MAX_COLUMNS - 1:
        return "semana"
    if dias / 30 <= config.GRID_MAX_COLUMNS - 2:
        return "mês"
    return "ano"


def _inicio_do_periodo(dia: date, unidade: str) -> date:
    if unidade == "semana":
        return dia - timedelta(days=dia.weekday())
    if unidade == "mês":
        return dia.replace(day=1)
    if unidade == "ano":
        return dia.replace(month=1, day=1)
    return dia


def _proximo_periodo(inicio: date, unidade: str) -> date:
    passo = {"dia": 1, "semana": 7, "mês": 32, "ano": 366}[unidade]
    return _inicio_do_periodo(inicio + timedelta(days=passo), unidade)


def _coluna(inicio: date, unidade: str) -> tuple[str, GridColumn]:
    """Devolve o rótulo do grupo (mês ou ano) e a coluna do período."""
    mes = MESES[inicio.month - 1]
    if unidade == "ano":
        return "", GridColumn(label=str(inicio.year), title=str(inicio.year))
    if unidade == "mês":
        return str(inicio.year), GridColumn(label=mes[0], title=f"{mes}/{inicio.year}")
    data = inicio.strftime("%d/%m/%Y")
    return f"{mes}/{inicio.year}", GridColumn(
        label=str(inicio.day),
        title=data if unidade == "dia" else f"semana de {data}",
        is_weekend=unidade == "dia" and inicio.weekday() >= 5,
    )


def _diario(
    commits: list[Commit],
    autores: list[AuthorStats],
    prazos: dict[str, date] | None = None,
) -> CommitGrid:
    """Commits por autor e período, na maior resolução que couber na tela."""
    datas = [commit.committed_at.date() for commit in commits]
    inicio, fim = min(datas), max(datas)
    unidade = _unidade_do_diario(inicio, fim)

    periodos: list[date] = []
    atual = _inicio_do_periodo(inicio, unidade)
    while atual <= fim:
        periodos.append(atual)
        atual = _proximo_periodo(atual, unidade)
    indice = {periodo: i for i, periodo in enumerate(periodos)}

    colunas: list[GridColumn] = []
    grupos: list[GridGroup] = []
    for periodo in periodos:
        rotulo, coluna = _coluna(periodo, unidade)
        colunas.append(coluna)
        if grupos and grupos[-1].label == rotulo:
            grupos[-1].span += 1
        else:
            grupos.append(GridGroup(label=rotulo, span=1))

    for nome, dia in (prazos or {}).items():
        posicao = indice.get(_inicio_do_periodo(dia, unidade))
        if posicao is not None:
            anterior = colunas[posicao].deadline
            colunas[posicao].deadline = f"{anterior} e {nome}" if anterior else nome

    contagem: dict[str, list[int]] = defaultdict(lambda: [0] * len(periodos))
    totais = [0] * len(periodos)
    for commit, data in zip(commits, datas):
        posicao = indice[_inicio_do_periodo(data, unidade)]
        contagem[commit.author_email][posicao] += 1
        totais[posicao] += 1

    visiveis = autores[: config.GRID_MAX_AUTHORS]
    linhas = [
        GridRow(
            author_name=autor.name,
            cells=contagem[autor.email],
            total=autor.commit_count,
            percentage=autor.commit_pct,
            low_participation=autor.low_participation,
            email_count=len(autor.emails),
        )
        for autor in visiveis
    ]
    return CommitGrid(
        unit=unidade,
        groups=grupos,
        columns=colunas,
        rows=linhas,
        totals=totais,
        max_cell=max(max(linha.cells) for linha in linhas),
        hidden_authors=len(autores) - len(visiveis),
    )


def _atividade_recente(commits: list[Commit]) -> RecentActivityData:
    """Atividade por autor nos últimos N dias corridos a partir de agora.

    Diferente de `_janela_final` (ancorada no último commit do histórico,
    usada para detectar corrida de última hora), aqui a âncora é o
    momento real da análise — o que interessa para saber quem está
    trabalhando "agora", perto de um prazo.
    """
    agora = datetime.now(timezone.utc)
    curto_dias = config.RECENT_ACTIVITY_SHORT_DAYS
    longo_dias = config.RECENT_ACTIVITY_LONG_DAYS
    limite_curto = agora - timedelta(days=curto_dias)
    limite_longo = agora - timedelta(days=longo_dias)

    por_autor: dict[str, list[Commit]] = defaultdict(list)
    for commit in commits:
        por_autor[commit.author_email].append(commit)

    autores: list[RecentAuthorActivity] = []
    for email, grupo in por_autor.items():
        nome = Counter(commit.author_name for commit in grupo).most_common(1)[0][0]
        recentes_longo = [c for c in grupo if c.committed_at >= limite_longo]
        recentes_curto = [c for c in recentes_longo if c.committed_at >= limite_curto]
        ultimo = max(commit.committed_at for commit in grupo)

        insercoes = remocoes = 0
        for commit in recentes_longo:
            ins, dele = _linhas(commit)
            insercoes += ins
            remocoes += dele

        mensagens = sorted(recentes_longo, key=lambda c: c.committed_at, reverse=True)[
            : config.RECENT_ACTIVITY_MAX_MESSAGES
        ]

        autores.append(
            RecentAuthorActivity(
                author_email=email,
                author_name=nome,
                commits_short_window=len(recentes_curto),
                commits_long_window=len(recentes_longo),
                insertions_long_window=insercoes,
                deletions_long_window=remocoes,
                active_days_long_window=len({c.committed_at.date() for c in recentes_longo}),
                days_since_last_commit=(agora - ultimo).days,
                last_commit_at=ultimo,
                recent_messages=[
                    RecentMessage(
                        date=commit.committed_at.strftime("%d/%m/%Y"),
                        summary=commit.message_summary.strip() or "(sem mensagem)",
                        sha_short=commit.sha_short,
                    )
                    for commit in mensagens
                ],
            )
        )

    autores.sort(key=lambda a: (a.commits_long_window, a.commits_short_window), reverse=True)
    truncado = len(autores) > config.RECENT_ACTIVITY_MAX_AUTHORS
    return RecentActivityData(
        authors=autores[: config.RECENT_ACTIVITY_MAX_AUTHORS],
        short_window_days=curto_dias,
        long_window_days=longo_dias,
        reference_at=agora,
        truncated=truncado,
    )


def _tipos(commits: list[Commit], autores: list[AuthorStats]) -> CommitTypeStats:
    total = len(commits)
    contagem: Counter[str] = Counter(_tipo(commit) for commit in commits)
    tipos = [
        TypeCount(
            commit_type=tipo,
            count=qtd,
            percentage=_percentual(qtd, total),
        )
        for tipo, qtd in contagem.most_common()
    ]

    por_autor = [
        AuthorTypeRow(
            author_email=autor.email,
            author_name=autor.name,
            counts=[
                next((t.count for t in autor.top_commit_types if t.commit_type == tipo.commit_type), 0)
                for tipo in tipos
            ],
        )
        for autor in autores
    ]

    com_escopo = sum(1 for commit in commits if commit.cc_scope)
    escopos = Counter(
        commit.cc_scope for commit in commits if commit.cc_scope
    )
    top_escopos = [
        ScopeCount(scope=escopo, count=qtd) for escopo, qtd in escopos.most_common()
    ]
    return CommitTypeStats(
        types=tipos,
        by_author=por_autor,
        with_scope_count=com_escopo,
        top_scopes=top_escopos,
    )


def _calendario(commits: list[Commit]) -> pd.DatetimeIndex:
    inicio = min(commit.committed_at.date() for commit in commits)
    fim = max(commit.committed_at.date() for commit in commits)
    return pd.date_range(inicio, fim, freq="D")


def _linha_do_tempo(commits: list[Commit]) -> TimelineData:
    registros = []
    for commit in commits:
        data = commit.committed_at.date().isoformat()
        registros.append(
            {
                "date": data,
                "author_email": commit.author_email,
                "author_name": commit.author_name,
            }
        )
    quadro = pd.DataFrame(registros)
    por_dia = quadro.groupby("date").size()

    calendario = _calendario(commits)
    serie = pd.Series(
        [int(por_dia.get(dia.date().isoformat(), 0)) for dia in calendario]
    )
    media = float(serie.mean())
    desvio = float(serie.std(ddof=0)) if len(serie) > 1 else 0.0
    limiar = media + 2 * desvio if desvio > 0 else float("inf")

    por_autor_dia: dict[str, Counter[tuple[str, str]]] = defaultdict(Counter)
    for linha in registros:
        por_autor_dia[linha["date"]][(linha["author_email"], linha["author_name"])] += 1

    pontos: list[TimelinePoint] = []
    for dia in calendario:
        chave = dia.date().isoformat()
        qtd = int(por_dia.get(chave, 0))
        autores = [
            AuthorCount(author_email=email, author_name=nome, count=n)
            for (email, nome), n in por_autor_dia[chave].most_common()
        ]
        pontos.append(
            TimelinePoint(
                date=chave,
                count=qtd,
                is_outlier=qtd > limiar,
                by_author=autores,
            )
        )
    return TimelineData(points=pontos, note=NOTA_FUSO)


def _rotulos_buckets(limites: list[int]) -> list[str]:
    rotulos = []
    anterior = 0
    for limite in limites:
        rotulos.append(f"≤{limite}" if anterior == 0 else f"{anterior}–{limite}")
        anterior = limite + 1
    rotulos.append(f"{anterior}+")
    return rotulos


def _tamanho_commits(commits: list[Commit]) -> list[CommitSizeBucket]:
    limites = config.COMMIT_SIZE_BUCKET_EDGES
    rotulos = _rotulos_buckets(limites)
    contagem = [0] * len(rotulos)
    for commit in commits:
        ins, dele = _linhas(commit)
        total = ins + dele
        indice = next(
            (i for i, limite in enumerate(limites) if total <= limite), len(limites)
        )
        contagem[indice] += 1
    return [
        CommitSizeBucket(label=rotulo, count=qtd) for rotulo, qtd in zip(rotulos, contagem)
    ]


def _heatmap(commits: list[Commit]) -> HeatmapData:
    matriz = [[0 for _ in range(24)] for _ in range(7)]
    for commit in commits:
        instante = commit.committed_at
        matriz[instante.weekday()][instante.hour] += 1
    return HeatmapData(matrix=matriz, weekday_labels=DIAS_SEMANA, note=NOTA_FUSO)


def _hotspots(commits: list[Commit]) -> FileHotspotStats:
    por_arquivo: dict[str, dict[str, int]] = defaultdict(
        lambda: {"commits": 0, "insertions": 0, "deletions": 0}
    )
    autores_por_arquivo: dict[str, set[str]] = defaultdict(set)
    por_extensao: dict[str, dict[str, int]] = defaultdict(
        lambda: {"commits": 0, "changed": 0}
    )
    cruzamento: Counter[tuple[str, str, str]] = Counter()

    for commit in commits:
        vistos: set[str] = set()
        extensoes_vistas: set[str] = set()
        for arquivo in commit.files_changed:
            stats = por_arquivo[arquivo.path]
            stats["commits"] += 1
            stats["insertions"] += arquivo.insertions
            stats["deletions"] += arquivo.deletions
            autores_por_arquivo[arquivo.path].add(commit.author_email)
            cruzamento[(arquivo.path, commit.author_email, commit.author_name)] += 1
            vistos.add(arquivo.path)
            extensao = Path(arquivo.path).suffix.lower() or "(sem extensão)"
            if extensao not in extensoes_vistas:
                por_extensao[extensao]["commits"] += 1
                extensoes_vistas.add(extensao)
            por_extensao[extensao]["changed"] += arquivo.insertions + arquivo.deletions

    arquivos = [
        FileStats(
            path=caminho,
            commit_count=dados["commits"],
            insertions=dados["insertions"],
            deletions=dados["deletions"],
            total_changed=dados["insertions"] + dados["deletions"],
            author_count=len(autores_por_arquivo[caminho]),
        )
        for caminho, dados in por_arquivo.items()
    ]
    top_commits = sorted(arquivos, key=lambda item: item.commit_count, reverse=True)[
        : config.TOP_FILES
    ]
    top_linhas = sorted(arquivos, key=lambda item: item.total_changed, reverse=True)[
        : config.TOP_FILES
    ]
    extensoes = [
        ExtensionStats(
            extension=ext,
            commit_count=dados["commits"],
            total_changed=dados["changed"],
        )
        for ext, dados in por_extensao.items()
    ]
    extensoes.sort(key=lambda item: item.total_changed, reverse=True)

    cruzado = [
        FileAuthorCross(
            path=caminho,
            author_email=email,
            author_name=nome,
            commit_count=qtd,
        )
        for (caminho, email, nome), qtd in cruzamento.most_common(100)
    ]

    dono_unico = [arquivo for arquivo in arquivos if arquivo.author_count == 1]
    dono_unico.sort(key=lambda item: item.commit_count, reverse=True)

    return FileHotspotStats(
        top_by_commits=top_commits,
        top_by_lines=top_linhas,
        by_extension=extensoes,
        file_author_cross=cruzado,
        single_owner_files=dono_unico[: config.TOP_FILES],
        single_owner_count=len(dono_unico),
    )


def _normalizar_mensagem(texto: str) -> str:
    return _PONTUACAO_RE.sub("", texto.lower()).strip()


def _baixa_participacao(autores: list[AuthorStats], total: int) -> list[AttentionFlag]:
    poucos = [autor for autor in autores if autor.low_participation]
    if not poucos:
        return []
    limiar = format_number(round(config.participation_threshold_pct(len(autores)), 1))
    if len(poucos) > 5:
        return [
            AttentionFlag(
                kind="baixa_participacao",
                message=(
                    f"{format_number(len(poucos))} autores têm menos de {limiar}% dos commits, "
                    "metade do que caberia a cada um."
                ),
                details="",
            )
        ]
    return [
        AttentionFlag(
            kind="baixa_participacao",
            message=(
                f"{autor.name} fez {format_number(autor.commit_count)} dos "
                f"{format_number(total)} commits ({format_number(autor.commit_pct)}%), "
                f"menos da metade do que caberia a cada autor."
            ),
            details=autor.email,
        )
        for autor in poucos
    ]


def _pontos_de_atencao(
    commits: list[Commit], autores: list[AuthorStats]
) -> list[AttentionFlag]:
    flags = _baixa_participacao(autores, len(commits))
    # Merges têm mensagem automática e repetem linhas já contadas nos commits.
    diretos = [commit for commit in commits if not commit.is_merge]

    curtas = [
        commit
        for commit in diretos
        if len(commit.message_summary.strip()) < config.SHORT_MESSAGE_CHARS
    ]
    if curtas:
        flags.append(
            AttentionFlag(
                kind="mensagem_curta",
                message=(
                    f"{format_number(len(curtas))} commit(s) com mensagem vazia ou com menos de "
                    f"{config.SHORT_MESSAGE_CHARS} caracteres."
                ),
                details="",
                shas=[c.sha_short for c in curtas[:8]],
            )
        )

    enormes = []
    for commit in diretos:
        ins, dele = _linhas(commit)
        if ins + dele >= config.HUGE_COMMIT_LINES:
            enormes.append(commit)
    if enormes:
        flags.append(
            AttentionFlag(
                kind="commit_enorme",
                message=(
                    f"{format_number(len(enormes))} commit(s) alteram {format_number(config.HUGE_COMMIT_LINES)} "
                    "linhas ou mais de uma vez — possível trabalho acumulado."
                ),
                details="",
                shas=[c.sha_short for c in enormes[:8]],
            )
        )

    repetidas: dict[str, list[Commit]] = defaultdict(list)
    for commit in diretos:
        chave = _normalizar_mensagem(commit.message_summary)
        if chave:
            repetidas[chave].append(commit)
    genericas = [
        (chave, grupo)
        for chave, grupo in repetidas.items()
        if len(grupo) >= config.REPEATED_MESSAGE_MIN
    ]
    genericas.sort(key=lambda item: len(item[1]), reverse=True)
    for chave, grupo in genericas[:5]:
        flags.append(
            AttentionFlag(
                kind="mensagem_repetida",
                message=(
                    f'A mensagem "{grupo[0].message_summary.strip()}" aparece '
                    f"{format_number(len(grupo))} vezes."
                ),
                details=chave,
            )
        )

    por_email: dict[str, list[Commit]] = defaultdict(list)
    for commit in commits:
        por_email[commit.author_email].append(commit)
    for email, grupo in por_email.items():
        if len(grupo) < 2:
            continue
        dias = {commit.committed_at.date() for commit in grupo}
        if len(dias) == 1:
            nome = grupo[0].author_name
            flags.append(
                AttentionFlag(
                    kind="concentracao_temporal",
                    message=(
                        f"Todos os {format_number(len(grupo))} commits de {nome} "
                        f"ocorreram no mesmo dia ({next(iter(dias)).strftime('%d/%m/%Y')})."
                    ),
                    details=email,
                )
            )

    if len(commits) >= 2:
        inicio = min(commit.committed_at for commit in commits)
        fim = max(commit.committed_at for commit in commits)
        if fim - inicio >= timedelta(hours=config.LAST_WINDOW_HOURS * 2):
            janela = _janela_final(commits, config.LAST_WINDOW_HOURS)
            pct = _percentual(len(janela), len(commits))
            if pct >= config.LAST_WINDOW_RUSH_THRESHOLD_PCT:
                flags.append(
                    AttentionFlag(
                        kind="corrida_final",
                        message=(
                            f"{format_number(len(janela))} commit(s) ({format_number(pct)}%) ocorreram nas últimas "
                            f"{config.LAST_WINDOW_HOURS}h do histórico — possível "
                            "corrida de última hora."
                        ),
                        details="",
                        shas=[c.sha_short for c in janela[:8]],
                    )
                )

    reverts = [
        commit
        for commit in commits
        if commit.cc_type == "revert"
        or (commit.is_merge and "revert" in commit.message_summary.lower())
    ]
    if reverts:
        flags.append(
            AttentionFlag(
                kind="revert",
                message=f"{format_number(len(reverts))} revert(s) ou merge(s) de reversão encontrados.",
                details="",
                shas=[c.sha_short for c in reverts[:8]],
            )
        )

    return flags
