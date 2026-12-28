from datetime import datetime, timedelta, timezone

import pytest

import config
from models.commit import Commit, FileChange
from services.analyzer import TIPO_NAO_PADRONIZADO, build_report
from services.conventional_commits import enrich_commit
from services.trailers import enrich_coauthors


def _dt(dia: int, hora: int = 10) -> datetime:
    return datetime(2024, 3, dia, hora, 0, tzinfo=timezone(timedelta(hours=-3)))


def _ha_dias(dias: float) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=dias)


def _commit(
    summary: str,
    email: str = "ana@example.com",
    nome: str = "Ana",
    dia: int = 15,
    hora: int = 10,
    arquivos: list[FileChange] | None = None,
    is_merge: bool = False,
    mensagem_completa: str | None = None,
    quando: datetime | None = None,
) -> Commit:
    mensagem = mensagem_completa if mensagem_completa is not None else summary
    commit = Commit(
        sha="a" * 40,
        sha_short="aaaaaaa",
        author_name=nome,
        author_email=email,
        committed_at=quando if quando is not None else _dt(dia, hora),
        message=mensagem,
        message_summary=summary,
        is_merge=is_merge,
        files_changed=arquivos or [FileChange("app.py", 10, 2)],
    )
    enrich_commit(commit)
    enrich_coauthors(commit)
    return commit


class TestBuildReport:
    def test_resumo_executivo(self) -> None:
        commits = [
            _commit("feat: um", email="ana@example.com", dia=15),
            _commit("fix: dois", email="bruno@example.com", dia=16),
            _commit("sem padrao", email="ana@example.com", dia=17),
        ]
        commits[2].files_changed = [FileChange("app.py", 5, 1)]
        relatorio = build_report(commits, "https://github.com/o/r")
        assert relatorio.summary.total_commits == 3
        assert relatorio.summary.total_authors == 2
        assert relatorio.summary.conventional_adherence_pct == 66.7
        assert relatorio.summary.merge_commits == 0
        assert relatorio.summary.total_insertions == 25
        assert relatorio.summary.total_deletions == 5
        assert relatorio.summary.analysis_limited is False

    def test_autores_agrupam_por_email(self) -> None:
        commits = [
            _commit("feat: a", nome="Ana", email="ana@example.com", dia=15),
            _commit("feat: b", nome="Ana Silva", email="ana@example.com", dia=16),
            _commit("feat: c", nome="Ana Silva", email="ana@example.com", dia=17),
            _commit("feat: d", nome="Bruno", email="bruno@example.com", dia=17),
        ]
        relatorio = build_report(commits, "https://github.com/o/r")
        ana = next(a for a in relatorio.authors if a.email == "ana@example.com")
        assert ana.name == "Ana Silva"
        assert ana.commit_count == 3
        assert ana.commit_pct == 75.0

    def test_tipo_nao_padronizado(self) -> None:
        commits = [
            _commit("feat: um"),
            _commit("wip"),
        ]
        relatorio = build_report(commits, "https://github.com/o/r")
        tipos = {item.commit_type: item.count for item in relatorio.commit_types.types}
        assert tipos["feat"] == 1
        assert tipos[TIPO_NAO_PADRONIZADO] == 1

    def test_heatmap_usa_hora_local_do_commit(self) -> None:
        commits = [_commit("feat: noite", hora=22, dia=16)]
        # 16/03/2024 foi sábado (weekday=5), hora 22
        relatorio = build_report(commits, "https://github.com/o/r")
        assert relatorio.time_heatmap.matrix[5][22] == 1
        assert relatorio.time_heatmap.weekday_labels[5] == "Sábado"

    def test_hotspots_por_extensao(self) -> None:
        commits = [
            _commit(
                "feat: arquivos",
                arquivos=[
                    FileChange("app.py", 10, 0),
                    FileChange("index.html", 4, 1),
                ],
            )
        ]
        relatorio = build_report(commits, "https://github.com/o/r")
        extensoes = {e.extension: e for e in relatorio.file_hotspots.by_extension}
        assert ".py" in extensoes
        assert ".html" in extensoes
        assert extensoes[".py"].total_changed == 10

    def test_mensagem_curta_e_repetida(self) -> None:
        commits = [
            _commit("fix"),
            _commit("ajustes"),
            _commit("Ajustes!"),
            _commit("AJUSTES"),
        ]
        relatorio = build_report(commits, "https://github.com/o/r")
        kinds = {flag.kind for flag in relatorio.attention_flags}
        assert "mensagem_curta" in kinds
        assert "mensagem_repetida" in kinds

    def test_commit_enorme(self) -> None:
        commits = [
            _commit(
                "feat: lote",
                arquivos=[FileChange("big.py", 400, 150)],
            )
        ]
        relatorio = build_report(commits, "https://github.com/o/r")
        assert any(flag.kind == "commit_enorme" for flag in relatorio.attention_flags)

    def test_revert_e_concentracao(self) -> None:
        commits = [
            _commit("revert: desfaz login", email="ana@example.com", dia=15),
            _commit("feat: outro", email="ana@example.com", dia=15, hora=11),
        ]
        relatorio = build_report(commits, "https://github.com/o/r")
        kinds = {flag.kind for flag in relatorio.attention_flags}
        assert "revert" in kinds
        assert "concentracao_temporal" in kinds

    def test_outlier_na_timeline(self) -> None:
        commits = [_commit("feat: calmo", dia=10)]
        for _ in range(10):
            commits.append(_commit("feat: pico", dia=20))
        relatorio = build_report(commits, "https://github.com/o/r")
        pico = next(p for p in relatorio.timeline.points if p.date == "2024-03-20")
        calmo = next(p for p in relatorio.timeline.points if p.date == "2024-03-10")
        assert pico.is_outlier is True
        assert calmo.is_outlier is False
        assert pico.count == 10

    def test_coautoria_aparece_no_resumo_e_no_autor(self) -> None:
        commits = [
            _commit(
                "feat: dupla",
                email="ana@example.com",
                nome="Ana",
                dia=15,
                mensagem_completa=(
                    "feat: dupla\n\nCo-authored-by: Bruno Souza <bruno@example.com>"
                ),
            ),
            _commit("fix: solo", email="bruno@example.com", nome="Bruno Souza", dia=16),
        ]
        relatorio = build_report(commits, "https://github.com/o/r")
        assert relatorio.summary.commits_with_coauthors == 1
        bruno = next(a for a in relatorio.authors if a.email == "bruno@example.com")
        assert bruno.coauthored_commit_count == 1
        ana = next(a for a in relatorio.authors if a.email == "ana@example.com")
        assert ana.coauthored_commit_count == 0

    def test_arquivo_com_dono_unico(self) -> None:
        commits = [
            _commit(
                "feat: a",
                email="ana@example.com",
                dia=15,
                arquivos=[FileChange("solo.py", 5, 0)],
            ),
            _commit(
                "feat: b",
                email="ana@example.com",
                dia=16,
                arquivos=[FileChange("solo.py", 3, 0), FileChange("compartilhado.py", 2, 0)],
            ),
            _commit(
                "feat: c",
                email="bruno@example.com",
                nome="Bruno",
                dia=17,
                arquivos=[FileChange("compartilhado.py", 1, 0)],
            ),
        ]
        relatorio = build_report(commits, "https://github.com/o/r")
        caminhos_dono_unico = {a.path for a in relatorio.file_hotspots.single_owner_files}
        assert "solo.py" in caminhos_dono_unico
        assert "compartilhado.py" not in caminhos_dono_unico
        assert relatorio.file_hotspots.single_owner_count == 1

    def test_distribuicao_de_tamanho_de_commit(self) -> None:
        commits = [
            _commit("feat: pequeno", arquivos=[FileChange("a.py", 2, 0)]),
            _commit("feat: grande", dia=16, arquivos=[FileChange("b.py", 300, 0)]),
        ]
        relatorio = build_report(commits, "https://github.com/o/r")
        contagem = {b.label: b.count for b in relatorio.commit_size_buckets}
        assert contagem["≤10"] == 1
        assert contagem["201–500"] == 1

    def test_corrida_de_ultima_hora_gera_alerta(self) -> None:
        commits = [_commit("feat: antigo", dia=1, hora=8)]
        for i in range(9):
            commits.append(_commit(f"feat: rush {i}", dia=10, hora=23))
        relatorio = build_report(commits, "https://github.com/o/r")
        kinds = {flag.kind for flag in relatorio.attention_flags}
        assert "corrida_final" in kinds

    def test_diario_conta_commits_por_autor_e_dia(self) -> None:
        commits = [
            _commit("feat: a", email="ana@example.com", dia=15),
            _commit("feat: b", email="ana@example.com", dia=17),
            _commit("feat: c", email="bruno@example.com", nome="Bruno", dia=17),
        ]
        grade = build_report(commits, "https://github.com/o/r").commit_grid
        assert grade.unit == "dia"
        assert [c.label for c in grade.columns] == ["15", "16", "17"]
        assert [c.is_weekend for c in grade.columns] == [False, True, True]
        assert grade.rows[0].cells == [1, 0, 1]
        assert grade.totals == [1, 0, 2]

    @pytest.mark.parametrize(
        ("dias", "unidade"), [(61, "dia"), (62, "semana"), (420, "semana"), (900, "mês"), (5000, "ano")]
    )
    def test_diario_agrupa_projetos_longos(self, dias: int, unidade: str) -> None:
        inicio = _dt(1)
        commits = [_commit("feat: a", quando=inicio), _commit("feat: b", quando=inicio + timedelta(days=dias))]
        grade = build_report(commits, "https://github.com/o/r").commit_grid
        assert grade.unit == unidade
        assert len(grade.columns) <= config.GRID_MAX_COLUMNS
        assert sum(grupo.span for grupo in grade.groups) == len(grade.columns)
        assert sum(grade.totals) == 2

    def test_participacao_baixa_em_equipe_pequena(self) -> None:
        commits = [_commit(f"feat: {i}", dia=1 + i % 20) for i in range(30)]
        commits += [_commit(f"feat: {i}", email="b@x.com", nome="Bruno", dia=1 + i % 20) for i in range(30)]
        commits += [_commit("feat: x", email="d@x.com", nome="Diego", dia=20) for _ in range(2)]
        relatorio = build_report(commits, "https://github.com/o/r")
        assert [a.name for a in relatorio.authors if a.low_participation] == ["Diego"]
        aviso = next(f for f in relatorio.attention_flags if f.kind == "baixa_participacao")
        assert "Diego fez 2 dos 62 commits" in aviso.message

    def test_merge_nao_reduz_aderencia_nem_conta_como_mensagem_repetida(self) -> None:
        commits = [_commit("feat: a")] + [_commit("Merge branch 'main'", is_merge=True) for _ in range(3)]
        relatorio = build_report(commits, "https://github.com/o/r")
        assert relatorio.summary.conventional_adherence_pct == 100.0
        assert {t.commit_type: t.count for t in relatorio.commit_types.types} == {"merge": 3, "feat": 1}
        assert "mensagem_repetida" not in {f.kind for f in relatorio.attention_flags}

    def test_fuso_horario_sao_paulo(self) -> None:
        commits = [_commit("feat: a", dia=15)]
        relatorio = build_report(commits, "https://github.com/o/r")
        assert relatorio.generated_at_sp.tzinfo is not None
        assert relatorio.generated_at_sp.utcoffset() == timedelta(hours=-3)

    def test_atividade_recente_separa_janelas(self) -> None:
        commits = [
            _commit("feat: hoje", email="ana@example.com", quando=_ha_dias(1)),
            _commit("feat: semana passada", email="ana@example.com", quando=_ha_dias(10)),
            _commit("feat: mes passado", email="ana@example.com", quando=_ha_dias(25)),
            _commit("feat: antigo", email="ana@example.com", quando=_ha_dias(60)),
        ]
        relatorio = build_report(commits, "https://github.com/o/r")
        ana = next(
            a for a in relatorio.recent_activity.authors if a.author_email == "ana@example.com"
        )
        assert ana.commits_short_window == 1
        assert ana.commits_long_window == 3
        assert ana.active_days_long_window == 3
        assert ana.days_since_last_commit == 1

    def test_atividade_recente_inclui_autor_sem_atividade(self) -> None:
        commits = [
            _commit("feat: ativo", email="ana@example.com", quando=_ha_dias(1)),
            _commit("feat: sumiu", email="bruno@example.com", nome="Bruno", quando=_ha_dias(90)),
        ]
        relatorio = build_report(commits, "https://github.com/o/r")
        bruno = next(
            a for a in relatorio.recent_activity.authors if a.author_email == "bruno@example.com"
        )
        assert bruno.commits_short_window == 0
        assert bruno.commits_long_window == 0

    def test_atividade_recente_traz_mensagens_mais_novas_primeiro(self) -> None:
        commits = [
            _commit("feat: primeiro", email="ana@example.com", quando=_ha_dias(5)),
            _commit("feat: segundo", email="ana@example.com", quando=_ha_dias(2)),
        ]
        relatorio = build_report(commits, "https://github.com/o/r")
        ana = next(
            a for a in relatorio.recent_activity.authors if a.author_email == "ana@example.com"
        )
        assert [m.summary for m in ana.recent_messages] == ["feat: segundo", "feat: primeiro"]


class TestComparisonReport:
    def test_split_commits_by_phases(self) -> None:
        from services.analyzer import split_commits_by_phases

        c1 = _commit("fase 1", dia=10)
        c2 = _commit("fase 1 limite", dia=15, hora=23)
        c3 = _commit("fase 2", dia=16)
        c4 = _commit("fase 2 limite", dia=20, hora=20)
        c5 = _commit("atrasado", dia=25)

        cutoff_1 = _dt(15, hora=23).replace(minute=59, second=59)
        cutoff_2 = _dt(20, hora=23).replace(minute=59, second=59)

        f1, f2, after = split_commits_by_phases([c1, c2, c3, c4, c5], cutoff_1, cutoff_2)

        assert len(f1) == 2
        assert len(f2) == 2
        assert len(after) == 1
        assert after[0].message_summary == "atrasado"

    def test_filter_commits_until(self) -> None:
        from services.analyzer import filter_commits_until

        c1 = _commit("c1", dia=5)
        c2 = _commit("c2", dia=10)
        c3 = _commit("c3", dia=15)

        cutoff = _dt(10, hora=23)
        filtrados = filter_commits_until([c1, c2, c3], cutoff)
        assert len(filtrados) == 2
        assert [c.message_summary for c in filtrados] == ["c1", "c2"]

    def test_build_comparison_report_metricas_e_status(self) -> None:
        from services.analyzer import build_comparison_report

        f1 = [
            _commit("feat: ana na f1", email="ana@example.com", nome="Ana", dia=10),
            _commit("feat: bruno sumira", email="bruno@example.com", nome="Bruno", dia=12),
        ]
        f2 = [
            _commit("feat: ana continua 1", email="ana@example.com", nome="Ana", dia=16),
            _commit("fix: ana continua 2", email="ana@example.com", nome="Ana", dia=17),
            _commit("docs: carlos chegou", email="carlos@example.com", nome="Carlos", dia=18),
        ]
        after = [_commit("fix: atrasado", email="ana@example.com", dia=25)]

        d1 = _dt(15, 23)
        d2 = _dt(20, 23)

        report = build_comparison_report(f1, f2, after, "https://github.com/o/r", d1, d2)

        assert report.phase_1.total_commits == 2
        assert report.phase_2.total_commits == 3
        assert report.commits_after_deadline == 1

        # Checa status dos autores
        autores = {a.email: a for a in report.authors}
        assert autores["ana@example.com"].status_label == "Aumentou ritmo"
        assert autores["ana@example.com"].status_badge == "success"
        assert autores["ana@example.com"].commit_delta == 1  # 2 - 1

        assert autores["bruno@example.com"].status_label == "Inativo na Fase 2"
        assert autores["bruno@example.com"].status_badge == "danger"

        assert autores["carlos@example.com"].status_label == "Iniciou na Fase 2"
        assert autores["carlos@example.com"].status_badge == "info"

        # Checa insights gerados
        assert any("atuaram na Fase 1 mas não realizaram nenhum commit na Fase 2" in i for i in report.insights)
        assert any("começaram a commitar apenas na Fase 2" in i for i in report.insights)
        assert any("Entregas fora do prazo" in i for i in report.insights)

    def test_build_comparison_report_fase_vazia(self) -> None:
        """Garante que se uma fase tiver 0 commits, não há erro de divisão por zero."""
        from services.analyzer import build_comparison_report

        f1 = [_commit("feat: inicial", email="ana@example.com", dia=10)]
        f2: list = []
        after: list = []

        d1 = _dt(15, 23)
        d2 = _dt(20, 23)

        report = build_comparison_report(f1, f2, after, "https://github.com/o/r", d1, d2)
        assert report.phase_1.total_commits == 1
        assert report.phase_2.total_commits == 0
        assert report.phase_2.conventional_pct == 0.0
        assert any("Nenhum commit foi registrado no período da Fase 2" in i for i in report.insights)

    def test_comparativo_marca_prazos_e_historico_cortado(self) -> None:
        from services.analyzer import build_comparison_report

        report = build_comparison_report(
            [_commit("feat: a", dia=10)], [_commit("feat: b", dia=16)], [_commit("feat: c", dia=22)],
            "https://github.com/o/r", _dt(15, 23), _dt(20, 23), analysis_limited=True,
        )
        prazos = {c.label: c.deadline for c in report.commit_grid.columns if c.deadline}
        assert prazos == {"15": "Entrega 1", "20": "Entrega 2"}
        assert report.analysis_limited is True
        assert report.max_commits_limit == config.MAX_COMMITS
