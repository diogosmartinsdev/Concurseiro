
import hashlib
import re
import shutil
from pathlib import Path

import pymupdf

PORTAL = "https://conhecimento.fgv.br/concurso/inb2026"
ERRATA_2 = "https://conhecimento.fgv.br/sites/default/files/concursos/retificacao-2-inb.pdf"
CONSOLIDADO = "https://conhecimento.fgv.br/sites/default/files/concursos/minuta-edital-inb-2026-versao-final-retificado-2.pdf"
HASHES = {
    "edital": "9f7ae27502f7a61adfefa45a13b5b025cee148162bac11551acdcd2b20174c47",
    "retificacao": "37915acca789e7e27b83214c84d42da9bbf4d0a2cfa3c39c61ae735129e1cdc7",
}


def normalized(text):
    return " ".join(text.split())


def read_pilot(edital, retificacao):
    for name, path in (("edital", edital), ("retificacao", retificacao)):
        if not path.is_file():
            raise ValueError(f"Arquivo do piloto não encontrado: {path}")
        with path.open("rb") as source:
            if hashlib.file_digest(source, "sha256").hexdigest() != HASHES[name]:
                raise ValueError(f"O arquivo {path.name} diverge do PDF de referência deste piloto.")
    with pymupdf.open(edital) as pdf:
        syllabus = pdf[38].get_text("text", sort=True)
        excerpt = re.search(r"\bADMINISTRADOR\s+(1\..+?)\s+ADVOGADO\b", normalized(syllabus)).group(1)
        topics = re.split(r"\s+(?=\d{1,2}\.\s+[A-ZÀ-Ú])", excerpt)
        table = normalized(pdf[20].get_text("text", sort=True))
        if len(topics) != 23 or "60 150" not in table:
            raise ValueError("O conteúdo programático ou o quadro da prova não pôde ser conferido.")
    with pymupdf.open(retificacao) as pdf:
        page = pdf[0]
        w, h = page.rect.width, page.rect.height
        # O ato começa no rodapé da coluna esquerda e continua no topo da direita.
        right = normalized(page.get_text("text", clip=pymupdf.Rect(w * .51, 0, w, h * .79), sort=True))
        match = re.search(
            r"Leia-se:\s*FUNÇÃO:\s*ADMINISTRADOR\s*\(\.\.\.\)\s*REQUISITOS:\s*(.+?)\s*FUNÇÃO:",
            right,
        )
        if not match:
            raise ValueError("O requisito retificado de Administrador não pôde ser extraído da coluna direita.")
        requirement = match[1]
        left = page.get_text("text", clip=pymupdf.Rect(0, h * .84, w * .50, h * .95), sort=True)
        if PORTAL not in left or "Administração Pública" not in requirement:
            raise ValueError("O endereço da banca ou o requisito retificado não confere.")
    return {
        "name": "INB · Edital 01/2026", "role": "Administrador", "board": "FGV",
        "topics": topics, "requirement": requirement, "official": PORTAL,
        "exam": "10/01/2027, das 9h às 13h (Brasília). Data provável segundo os documentos conferidos.",
        "registrations": "A 2ª retificação estendeu as inscrições até 18/11/2026, às 16h (Brasília).",
        "weights": [["Português", 10, 30], ["Inglês", 10, 10], ["Conhecimento de Normas", 10, 20],
                    ["Específicos", 30, 90]],
        "sources": [
            {"title": "Edital enviado · Anexo I, p. 39", "url": "/api/documentos/edital#page=39"},
            {"title": "1ª retificação · DOU p. 102", "url": "/api/documentos/retificacao#page=1"},
            {"title": "2ª retificação · prazos", "url": ERRATA_2},
            {"title": "Edital consolidado na FGV", "url": CONSOLIDADO},
        ],
        "previous": {"title": "CPNU 2 · Bloco 5 (Administração), 2025 · FGV",
                     "url": "https://conhecimento.fgv.br/sites/default/files/concursos/b5501.pdf",
                     "selected": [
                         {"page": 13, "number": 36, "topic": "Planejamento e indicadores", "answer": "A"},
                         {"page": 13, "number": 39, "topic": "Gestão de projetos", "answer": "A"},
                         {"page": 15, "number": 48, "topic": "Logística reversa", "answer": "C"},
                     ],
                     "answers": "https://conhecimento.fgv.br/sites/default/files/concursos/cpnu_gabarito_oficial_definitivo_retificado_21.11.2025.pdf#page=9"},
    }


def archive_documents(folder, edital, retificacao):
    folder.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, path in (("edital", edital), ("retificacao", retificacao)):
        target = folder / f"{name}-{HASHES[name][:12]}.pdf"
        if not target.exists():
            temporary = target.with_suffix(".part")
            try:
                shutil.copyfile(path, temporary)
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
        paths[name] = target
    return paths
