"""Une e-mails diferentes que pertencem à mesma pessoa — sem I/O."""

from __future__ import annotations

import unicodedata
from collections import Counter, defaultdict

from models.commit import Commit


def unify_authors(commits: list[Commit]) -> list[Commit]:
    """Reescreve `author_email` com um único e-mail por pessoa.

    Junta e-mails que diferem só por maiúsculas e e-mails assinados com o mesmo
    nome completo. Nomes de uma palavra só ("João") não unem ninguém: em uma
    turma, é comum serem pessoas diferentes. Os e-mails originais continuam em
    `original_email`, para o relatório mostrar o que foi unido.
    """
    uso: Counter[str] = Counter()
    emails_por_nome: dict[str, set[str]] = defaultdict(set)
    for commit in commits:
        commit.original_email = commit.author_email
        commit.author_email = commit.author_email.strip().lower()
        uso[commit.author_email] += 1
        nome = _nome_completo(commit.author_name)
        if nome:
            emails_por_nome[nome].add(commit.author_email)

    # União transitiva: um e-mail usado com dois nomes liga os dois grupos.
    pai = {email: email for email in uso}

    def raiz(email: str) -> str:
        while pai[email] != email:
            email = pai[email]
        return email

    for emails in emails_por_nome.values():
        primeiro, *demais = sorted(emails)
        for email in demais:
            pai[raiz(email)] = raiz(primeiro)

    grupos: dict[str, list[str]] = defaultdict(list)
    for email in uso:
        grupos[raiz(email)].append(email)
    principal = {
        email: max(sorted(grupo), key=lambda e: uso[e])
        for grupo in grupos.values()
        for email in grupo
    }

    for commit in commits:
        commit.author_email = principal[commit.author_email]
        vistos = {commit.author_email}
        coautores = []
        for coautor in commit.co_authors:
            coautor.email = principal.get(coautor.email, coautor.email)
            if coautor.email not in vistos:
                vistos.add(coautor.email)
                coautores.append(coautor)
        commit.co_authors = coautores
    return commits


def _nome_completo(nome: str) -> str | None:
    sem_acento = unicodedata.normalize("NFKD", nome)
    sem_acento = "".join(c for c in sem_acento if not unicodedata.combining(c))
    partes = sem_acento.casefold().split()
    return " ".join(partes) if len(partes) >= 2 else None
