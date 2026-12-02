"""Descoberta e arquivo de editais revisados pelo administrador."""

import hashlib
import json
import logging
import re
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from functools import lru_cache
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
SEARCH_VERSION = 2
BRASILIA = timezone(timedelta(hours=-3))
PDF_HOSTS = {
    "www.vunesp.com.br", "documento.vunesp.com.br",
    "concursos.ibfc.org.br", "fs.ibfc.org.br", "anexos-r2.selecao.net.br",
    "conhecimento.fgv.br",
}
MAX_PDF = 25 * 1024 * 1024
LOG = logging.getLogger(__name__)


class PortalPage(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.in_title = False
        self.heading = None
        self.headings = []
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
        if tag in ("h1", "h2", "h3"):
            self.heading = []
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
        if tag in ("h1", "h2", "h3") and self.heading is not None:
            self.headings.append(" ".join("".join(self.heading).split()))
            self.heading = None

        if tag == "a" and self.anchor:
            href, words = self.anchor
            self.anchors.append((href, " ".join("".join(words).split())))
            self.anchor = None
        if tag == "script":
            self.in_params = False

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)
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
    if not any(simple(heading) == "concurso - inscricoes abertas" for heading in listing.headings):
        raise ValueError("A lista de inscrições abertas mudou de formato.")
    listed = {code: url for code, url in listing.links.items()
              if any(urljoin(SOURCE, href).rstrip("/") == url and simple(label) == "saiba mais"
                     for href, label in listing.anchors)}
    if not listed and not any(word in text for word in (
        "nenhum concurso", "nenhum projeto", "nenhum resultado", "não foram encontrados",
    )):
        raise ValueError("A fonte não confirmou se há inscrições abertas.")
    def describe(project):
        code, url = project
        page = None
        try:
            page = read_page(url)
            title = " ".join("".join(page.title).split())
            if not title or title.startswith("Fundação Vunesp"):
                title = f"Concurso {code}"
        except (OSError, ValueError):
            title = f"Concurso {code}"
        return confirmed_result(title, url, page, code=code, open_list=True)

    with ThreadPoolExecutor(max_workers=4) as workers:
        return [row for row in workers.map(describe, list(listed.items())[:20]) if row]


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


REGISTRATION = re.compile(
    r"inscricoes\s*:?\s*(?:de\s+)?(\d{1,2}/\d{1,2}/\d{4})"
    r"(?:\s+(?:as\s+)?(\d{1,2}:\d{2}))?\s*(?:a|ate|[-–])\s*"
    r"(\d{1,2}/\d{1,2}/\d{4})(?:\s+(?:as\s+)?(\d{1,2}:\d{2}))?"
)


MONTHS = {name: number for number, name in enumerate(
    "janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split(), 1,
)}
WRITTEN_REGISTRATION = re.compile(
    r"(?:inscricoes (?:serao|poderao ser) (?:realizadas|efetuadas|feitas)|periodo de inscricoes)"
    r".{0,190}?das (\d{1,2})h(\d{2})? (?:do dia )?(\d{1,2}) de (\w+) de (\d{4})"
    r" (?:as|ate as) (\d{1,2})h(\d{2})? (?:do dia )?(\d{1,2}) de (\w+) de (\d{4})"
)


def official_pdf_url(url):
    item = urlsplit(url)
    return (item.scheme == "https" and item.netloc in PDF_HOSTS
            and item.path.lower().endswith(".pdf"))


def opening_pdf(page, contest_url):
    links = set()
    updated = set()
    for href, label in page.anchors:
        url = urljoin(contest_url, href)
        title = simple(label)
        if official_pdf_url(url) and (
            title == "edital" or title.startswith(("edital de abertura", "edital consolidado", "edital (retificado"))
        ):
            links.add(url)
            if title.startswith(("edital consolidado", "edital (retificado")):
                updated.add(url)
    preferred = updated or links
    return preferred.pop() if len(preferred) == 1 else None


def parse_registration(text):
    words = simple(text)
    intervals = REGISTRATION.findall(words)
    try:
        if intervals:
            start, start_hour, end, end_hour = max(intervals, key=lambda row: bool(row[1]) + bool(row[3]))
            start_at = datetime.strptime(f"{start} {start_hour or '00:00'}", "%d/%m/%Y %H:%M").replace(tzinfo=BRASILIA)
            end_at = datetime.strptime(f"{end} {end_hour or '00:00'}", "%d/%m/%Y %H:%M").replace(tzinfo=BRASILIA)
            return start_at, end_at, bool(start_hour), bool(end_hour)
        written = WRITTEN_REGISTRATION.search(words)
        if written:
            start_h, start_m, start_d, start_month, start_y, end_h, end_m, end_d, end_month, end_y = written.groups()
            start_at = datetime(int(start_y), MONTHS[start_month], int(start_d), int(start_h), int(start_m or 0), tzinfo=BRASILIA)
            end_at = datetime(int(end_y), MONTHS[end_month], int(end_d), int(end_h), int(end_m or 0), tzinfo=BRASILIA)
            return start_at, end_at, True, True
    except (ValueError, KeyError):
        return None
    return None


def official_pdf_period(url):
    raw, _ = read_remote(url, limit=MAX_PDF)
    with pymupdf.open(stream=raw, filetype="pdf") as pdf:
        return parse_registration(" ".join(pdf[index].get_text() for index in range(min(18, len(pdf)))))


def confirmed_result(title, url, page, *, code=None, open_list=False, check_pdf=False):
    now = datetime.now(BRASILIA)
    pdf_url = opening_pdf(page, url) if page else None
    period = parse_registration(" ".join(page.text)) if page else None
    if period is None and check_pdf and pdf_url:
        labels = [simple(label) for _, label in page.anchors]
        has_changes = any(label.startswith("retificacao") or re.match(r"\d+[ao]?[. ]+retificacao", label) for label in labels)
        consolidated = any(label.startswith(("edital consolidado", "edital (retificado")) for label in labels)
        if not has_changes or consolidated:
            try:
                period = official_pdf_period(pdf_url)
            except (OSError, ValueError, pymupdf.FileDataError):
                return None
    deadline = None
    if period:
        start, end, start_hour, end_hour = period
        if open_list and not end_hour:
            end += timedelta(days=1)
        if not open_list and not start_hour:
            start += timedelta(days=1)
        if not start <= now < end:
            return None
        deadline = end.isoformat()
    elif not open_list:
        return None
    item = result(title, url, "Inscrições abertas")
    return {**item, "code": code or item["code"], "confirmed_open": True, "open_until": deadline,
            "pdf_url": pdf_url}


def ibfc_contests():
    page = read_page(IBFC)
    if not any(simple(heading) == "inscricoes abertas" for heading in page.headings):
        raise ValueError("Índice de inscrições do IBFC não reconhecido.")
    found = {}
    for href, label in page.anchors:
        url = urljoin(IBFC, href)
        parsed = urlsplit(url)
        words = simple(label)
        if (parsed.scheme == "https" and parsed.netloc == "concursos.ibfc.org.br"
                and re.fullmatch(r"/informacoes/[0-9]+/?", parsed.path)
                and words and not words.startswith(("edital", "inscri"))):
            found.setdefault(url, label)
    def describe(entry):
        url, label = entry
        try:
            details = read_page(url)
        except (OSError, ValueError):
            details = None
        return confirmed_result(label, url, details, open_list=True)

    contests = [entry for entry in found.items() if "jovem aprendiz" not in simple(entry[1])][:20]
    with ThreadPoolExecutor(max_workers=4) as workers:
        return [row for row in workers.map(describe, contests) if row]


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
        try:
            details = read_page(url)
        except (OSError, ValueError):
            return None
        labels = [simple(label) for _, label in details.anchors]
        if "inscreva-se" in labels and not any(
            label.startswith(("suspensao", "cancelamento", "concurso suspenso")) for label in labels
        ):
            return confirmed_result(title, url, details, check_pdf=True)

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
    def verify(item):
        try:
            page = read_page(item["url"])
        except (OSError, ValueError):
            return None
        return confirmed_result(item["title"], item["url"], page)

    with ThreadPoolExecutor(max_workers=4) as workers:
        return [row for row in workers.map(verify, list(found.values())[:12]) if row]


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


SEDUC_MATERIALS = "https://conhecimento.fgv.br/concursos/concursoseducsp27/ec"
SEDUC_CODE = hashlib.sha256(SEDUC_MATERIALS.removesuffix("/ec").encode()).hexdigest()[:16]


@lru_cache(maxsize=256)
def document_label(path):
    try:
        with pymupdf.open(path, filetype="pdf") as pdf:
            heading = simple(pdf[0].get_text()[:500])
    except (OSError, RuntimeError):
        return "Documento do concurso"
    correction = re.search(r"edital de retificacao (?:n[. ]*o?[. ]*)?(\d+)", heading)
    if correction:
        return f"{int(correction.group(1))}ª retificação"
    if "edital de retificacao" in heading:
        return "Retificação do edital"
    if "edital de abertura" in heading:
        return "Edital de abertura"
    return "Documento do concurso"


class Notices:
    def __init__(self, root):
        self.root = root
        self.imports = root / "importados"
        self.imports.mkdir(parents=True, exist_ok=True)
        self.cache = root / "busca.json"
        self.search_lock = Lock()
        self.import_lock = Lock()

    def search_state(self):
        if self.cache.exists():
            saved = json.loads(self.cache.read_text(encoding="utf-8"))
            if saved.get("version") == SEARCH_VERSION:
                return saved
        return {"attempted_at": None, "sources": []}

    def open_sources(self):
        now = datetime.now(timezone.utc)
        sources = []
        for source in self.search_state()["sources"]:
            results = []
            checked = source.get("checked_at")
            if not source["error"] and checked and now - datetime.fromisoformat(checked) < timedelta(days=1, minutes=5):
                for row in source["results"]:
                    deadline = row.get("open_until")
                    if row.get("confirmed_open") and (not deadline or now < datetime.fromisoformat(deadline)):
                        results.append({**row, "has_official_pdf": official_pdf_url(row.get("pdf_url") or "")})
            sources.append({**source, "results": results})
        return sources

    def open_contest(self, code):
        if code:
            return next((row for source in self.open_sources() for row in source["results"] if row["code"] == code), None)

    def download_pdf(self, contest):
        url = contest.get("pdf_url")
        if not url or not official_pdf_url(url):
            raise ValueError("A fonte não disponibilizou um link identificável para o PDF do edital.")
        raw, _ = read_remote(url, MAX_PDF)
        with self.temporary_upload() as folder:
            temporary = folder / "download.pdf"
            temporary.write_bytes(raw)
            return self.archive(temporary, folder, contest["title"], contest["code"])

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
            write_json(self.cache, {"version": SEARCH_VERSION, "attempted_at": stamp, "sources": sources})
        finally:
            self.search_lock.release()

    def imported(self):
        records = [json.loads(path.read_text(encoding="utf-8"))
                   for path in self.imports.glob("*/edital.json") if FILE_ID.fullmatch(path.parent.name)]
        return sorted(records, key=lambda row: row["imported_at"], reverse=True)

    def library(self):
        groups = {}
        for row in self.imported():
            code = row.get("code")
            key = code or "manual:" + simple(row["title"])
            group = groups.setdefault(key, {"title": row["title"], "documents": []})
            if code == SEDUC_CODE:
                group["materials_url"] = SEDUC_MATERIALS
            path = self.pdf_path(row["id"])
            if path:
                group["documents"].append({
                    "id": row["id"], "pages": row["pages"], "label": document_label(path),
                })
        for group in groups.values():
            group["documents"].sort(key=lambda doc: doc["label"] != "Edital de abertura")
        return [group for group in groups.values() if group["documents"]]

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
