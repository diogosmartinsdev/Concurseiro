"""Descoberta e arquivo de editais revisados pelo administrador."""

import hashlib
import json
import logging
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import pymupdf

SOURCE = "https://www.vunesp.com.br/busca/concurso/inscricoes%20abertas"
HOST = "www.vunesp.com.br"
PROJECT = re.compile(r"[A-Z]{4}[0-9]{4}")
FILE_ID = re.compile(r"[a-z0-9-]+-[a-f0-9]{16}")
MAX_PDF = 25 * 1024 * 1024
LOG = logging.getLogger(__name__)


class PortalPage(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_title = False
        self.title = []
        self.links = {}
        self.anchors = []
        self.anchor = None
        self.params = []
        self.in_params = False
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag == "title":
            self.in_title = True
        if tag == "script" and dict(attrs).get("id") == "params":
            self.in_params = True
        if tag == "a":
            self.anchor = [dict(attrs).get("href") or "", []]
            location = urlsplit(urljoin(SOURCE, dict(attrs).get("href") or ""))
            code = location.path.strip("/")
            if location.scheme == "https" and location.netloc == HOST and PROJECT.fullmatch(code):
                self.links[code] = f"https://{HOST}/{code}"

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

        if tag == "a" and self.anchor:
            href, words = self.anchor
            self.anchors.append((href, " ".join("".join(words).split())))
            self.anchor = None
        if tag == "script":
            self.in_params = False

    def handle_data(self, data):
        if self.anchor:
            self.anchor[1].append(data)
        if self.in_params:
            self.params.append(data)
        self.text.append(data)
        if self.in_title:
            self.title.append(data)


class SameHostRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        location = urlsplit(newurl)
        if location.scheme != "https" or location.netloc != urlsplit(req.full_url).netloc:
            raise ValueError("A fonte redirecionou para outro domínio.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def read_remote(url, limit=3_000_000):
    req = Request(url, headers={"User-Agent": "Concurseiro/1.0", "Accept": "*/*"})
    with build_opener(SameHostRedirect).open(req, timeout=6) as response:
        raw = response.read(limit + 1)
        if len(raw) > limit:
            raise ValueError("A fonte excedeu o limite de leitura.")
        return raw, response.headers.get_content_charset() or "utf-8"


def read_page(url):
    raw, charset = read_remote(url)
    page = PortalPage()
    page.feed(raw.decode(charset, errors="replace"))
    return page


def find_open_contests():
    listing = read_page(SOURCE)
    text = " ".join(" ".join(listing.text).casefold().split())
    if "concurso - inscrições abertas" not in text:
        raise ValueError("A lista de inscrições abertas mudou de formato.")
    if not listing.links and not any(word in text for word in (
        "nenhum concurso", "nenhum projeto", "nenhum resultado", "não foram encontrados",
    )):
        raise ValueError("A fonte não confirmou se há inscrições abertas.")
    def describe(project):
        code, url = project
        try:
            page = read_page(url)
            title = " ".join("".join(page.title).split())
            if not title or title.startswith("Fundação Vunesp"):
                title = f"Concurso {code}"
        except (OSError, ValueError):
            title = f"Concurso {code}"
        return {"code": code, "title": title[:200], "url": url, "status": "Inscrições abertas na banca"}

    with ThreadPoolExecutor(max_workers=4) as workers:
        return list(workers.map(describe, list(listing.links.items())[:20]))


IBFC = "https://concursos.ibfc.org.br/index/abertos/"
FGV = "https://conhecimento.fgv.br/concursos"
DOU = "https://www.in.gov.br/leiturajornal?secao=do3"
PARA = "https://www.ioepa.com.br"
MUNICIPAL = "https://api.queridodiario.org.br/gazettes"


def simple(value):
    ascii_text = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return " ".join(ascii_text.casefold().split())


def opening(text):
    words = simple(text)
    return bool(re.search(r"edital.{0,180}(abertura|concurso publico)|concurso publico.{0,100}edital", words)) and not re.search(
        r"retifica|prorrog|homologa|convoca|resultado", words[:130],
    )


def result(title, url, status="Publicação recente · confira as inscrições"):
    return {"code": hashlib.sha256(url.encode()).hexdigest()[:16],
            "title": title.strip()[:200], "url": url, "status": status}


def ibfc_contests():
    page = read_page(IBFC)
    found = {}
    for href, label in page.anchors:
        url = urljoin(IBFC, href)
        parsed = urlsplit(url)
        words = simple(label)
        if (parsed.scheme == "https" and parsed.netloc == "concursos.ibfc.org.br"
                and re.fullmatch(r"/informacoes/[0-9]+/?", parsed.path)
                and words and not words.startswith(("edital", "inscri"))):
            found.setdefault(url, label)
    if not found and "inscricoes abertas" not in simple(" ".join(page.text)):
        raise ValueError("Índice de inscrições do IBFC não reconhecido.")
    return [result(label, url, "Inscrições abertas na banca") for url, label in found.items()
            if "jovem aprendiz" not in simple(label)][:30]


def fgv_contests():
    page = read_page(FGV)
    links = {}
    for href, title in page.anchors:
        url = urljoin(FGV, href)
        parsed = urlsplit(url)
        if (parsed.scheme == "https" and parsed.netloc == "conhecimento.fgv.br"
                and re.fullmatch(r"/concursos?/[a-zA-Z0-9_-]+", parsed.path)
                and simple(title).startswith(("concurso", "processo seletivo"))):
            links[url] = title
    if not links:
        raise ValueError("Índice de concursos da FGV não reconhecido.")

    def check(entry):
        url, title = entry
        details = read_page(url)
        if any(simple(label) == "inscreva-se" for _, label in details.anchors):
            return result(title, url, "Link de inscrição disponível · confirme o prazo")

    with ThreadPoolExecutor(max_workers=4) as workers:
        return [row for row in workers.map(check, list(links.items())[:12]) if row]


def dou_contests():
    day = (datetime.now(timezone.utc) - timedelta(hours=3)).date()
    found = {}
    readable = False
    for days_ago in range(5):
        date_url = DOU + "&data=" + (day - timedelta(days=days_ago)).strftime("%d-%m-%Y")
        try:
            page = read_page(date_url)
            data = json.loads("".join(page.params))["jsonArray"]
        except (OSError, ValueError, KeyError):
            continue
        if not isinstance(data, list):
            continue
        readable = True
        for item in data:
            slug = item.get("urlTitle", "")
            title = item.get("title") or item.get("titulo") or slug.replace("-", " ")
            if re.fullmatch(r"[A-Za-z0-9%_.-]+", slug) and opening(title):
                url = "https://www.in.gov.br/web/dou/-/" + slug
                found[url] = result(title, url)
    if not readable:
        raise ValueError("Edições da Seção 3 do DOU indisponíveis.")
    return list(found.values())[:30]


def para_contests():
    day = (datetime.now(timezone.utc) - timedelta(hours=3)).date()
    for offset in range(5):
        edition = day - timedelta(days=offset)
        if edition.weekday() >= 5:
            continue
        url = PARA + edition.strftime("/pages/%Y/%Y.%m.%d.DOE.pdf")
        try:
            raw, _ = read_remote(url, 35_000_000)
        except OSError as exc:
            if getattr(exc, "code", None) == 404:
                continue
            raise
        with pymupdf.open(stream=raw, filetype="pdf") as pdf:
            found = []
            for page in pdf:
                lines = [line.strip() for line in page.get_text().splitlines() if line.strip()]
                heading = next((line for line in lines if opening(line)), "")
                if not heading and opening(" ".join(lines[:25])):
                    heading = "Possível edital de concurso"
                if heading:
                    found.append(result(f"{heading} · edição de {edition:%d/%m/%Y}, p. {page.number + 1}",
                                        f"{url}#page={page.number + 1}"))
            return found[:20]
    raise ValueError("Não foi possível localizar uma edição recente do DOE-PA.")


def municipal_contests():
    day = (datetime.now(timezone.utc) - timedelta(hours=3)).date()
    query = urlencode({"querystring": '"concurso público" AND "edital de abertura"',
                       "since": (day - timedelta(days=7)).isoformat(), "size": 30, "number_of_excerpts": 1})
    raw, _ = read_remote(MUNICIPAL + "?" + query)
    editions = json.loads(raw)["gazettes"]
    found = []
    for edition in editions:
        url = edition.get("url") or ""
        location = urlsplit(url)
        if location.scheme == "https" and location.netloc and not location.username:
            municipality = edition.get("territory_name") or "Município"
            published = edition.get("date") or ""
            found.append(result(f"{municipality} · Diário Oficial de {published}", url,
                                "Possível edital na edição · confira as inscrições"))
    return found


SOURCES = (
    ("dou", "Diário Oficial da União · Seção 3", DOU, dou_contests),
    ("pa", "Diário Oficial do Estado do Pará", PARA, para_contests),
    ("municipal", "Diários municipais · Querido Diário", "https://queridodiario.ok.org.br/", municipal_contests),
    ("vunesp", "Fundação Vunesp", SOURCE, find_open_contests),
    ("ibfc", "IBFC", IBFC, ibfc_contests),
    ("fgv", "FGV Conhecimento", FGV, fgv_contests),
)


def collect_source(source, previous, now):
    key, label, url, fetch = source
    try:
        rows = fetch()
    except (OSError, ValueError, KeyError, pymupdf.FileDataError, TypeError, AttributeError) as exc:
        LOG.info("Falha ao consultar %s: %s", label, exc)
        return {**previous, "key": key, "label": label, "url": url, "error": True,
                "checked_at": previous.get("checked_at"), "results": previous.get("results", [])}
    return {"key": key, "label": label, "url": url, "error": False, "checked_at": now,
            "results": [{**row, "source": label} for row in rows]}


def write_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    temporary.replace(path)


class Notices:
    def __init__(self, root):
        self.root = root
        self.imports = root / "importados"
        self.imports.mkdir(parents=True, exist_ok=True)
        self.cache = root / "busca.json"
        self.search_lock = Lock()
        self.import_lock = Lock()

    def search_state(self):
        return json.loads(self.cache.read_text(encoding="utf-8")) if self.cache.exists() else {
            "attempted_at": None, "sources": [],
        }

    def refresh(self, manual=False):
        if not self.search_lock.acquire(blocking=False):
            return
        try:
            previous = self.search_state()
            now = datetime.now(timezone.utc)
            last = previous["attempted_at"]
            has_errors = any(source["error"] for source in previous["sources"])
            interval = timedelta(seconds=30) if manual else (
                timedelta(hours=1) if has_errors else timedelta(days=1)
            )
            if last and now - datetime.fromisoformat(last) < interval:
                return
            old = {source["key"]: source for source in previous["sources"]}
            stamp = now.isoformat()
            with ThreadPoolExecutor(max_workers=len(SOURCES)) as workers:
                sources = list(workers.map(
                    lambda source: collect_source(source, old.get(source[0], {}), stamp), SOURCES,
                ))
            write_json(self.cache, {"attempted_at": stamp, "sources": sources})
        finally:
            self.search_lock.release()

    def imported(self):
        records = [json.loads(path.read_text(encoding="utf-8"))
                   for path in self.imports.glob("*/edital.json") if FILE_ID.fullmatch(path.parent.name)]
        return sorted(records, key=lambda row: row["imported_at"], reverse=True)

    def archive(self, temporary_pdf, temporary_dir, title, code):
        with temporary_pdf.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                raise ValueError("Selecione um arquivo PDF válido.")
            stream.seek(0)
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        try:
            with pymupdf.open(temporary_pdf, filetype="pdf") as pdf:
                if pdf.needs_pass or not pdf.page_count:
                    raise ValueError("Envie um PDF com páginas e sem senha.")
                pages = pdf.page_count
        except (RuntimeError, pymupdf.FileDataError) as exc:
            raise ValueError("O PDF está inválido ou corrompido.") from exc

        stem = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode().lower()
        slug = re.sub(r"[^a-z0-9]+", "-", stem).strip("-")[:55].strip("-") or "edital"
        identifier = f"{slug}-{digest[:16]}"
        item = {"id": identifier, "title": title, "code": code, "pages": pages, "sha256": digest,
                "imported_at": datetime.now(timezone.utc).isoformat()}
        with self.import_lock:
            for saved in self.imported():
                if saved["sha256"] == digest:
                    return {**saved, "already_imported": True}
            temporary_pdf.replace(temporary_dir / "edital.pdf")
            write_json(temporary_dir / "edital.json", item)
            temporary_dir.replace(self.imports / identifier)
        return item

    @contextmanager
    def temporary_upload(self):
        with TemporaryDirectory(dir=self.imports, prefix="envio-") as folder:
            yield Path(folder)

    def pdf_path(self, identifier):
        if FILE_ID.fullmatch(identifier):
            path = self.imports / identifier / "edital.pdf"
            if path.is_file():
                return path
