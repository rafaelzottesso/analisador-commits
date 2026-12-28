from models.commit import CoAuthor
from services.identities import unify_authors
from tests.test_analyzer import _commit


def test_une_por_maiusculas_e_por_nome_completo() -> None:
    commits = [
        _commit("feat: a", nome="Ana Souza", email="ana@x.com"),
        _commit("feat: b", nome="Ana Souza", email="ANA@X.com"),
        _commit("feat: c", nome="ana  soúza", email="ana@casa.com"),
    ]
    unify_authors(commits)
    assert {c.author_email for c in commits} == {"ana@x.com"}
    assert commits[2].original_email == "ana@casa.com"


def test_primeiro_nome_igual_nao_une() -> None:
    commits = [
        _commit("feat: a", nome="João", email="joao1@x.com"),
        _commit("feat: b", nome="João", email="joao2@x.com"),
    ]
    unify_authors(commits)
    assert len({c.author_email for c in commits}) == 2


def test_coautor_segue_o_email_unido_e_nao_cita_o_proprio_autor() -> None:
    commits = [
        _commit("feat: a", nome="Ana Souza", email="ana@x.com"),
        _commit("feat: b", nome="Ana Souza", email="ana@x.com"),
        _commit("feat: c", nome="Ana Souza", email="ana@casa.com"),
        _commit("feat: d", nome="Bruno", email="bruno@x.com"),
    ]
    commits[0].co_authors = [CoAuthor("Ana Souza", "ana@casa.com")]
    commits[3].co_authors = [CoAuthor("Ana Souza", "ana@casa.com")]
    unify_authors(commits)
    assert commits[0].co_authors == []
    assert [c.email for c in commits[3].co_authors] == ["ana@x.com"]
