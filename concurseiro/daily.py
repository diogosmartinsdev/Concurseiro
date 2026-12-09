"""Questões diárias do cronograma de Desenvolvimento de Sistemas do Banestes."""

import json
import logging
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Event, Lock
from time import monotonic

from concurseiro import accounts, question_generator, study
from concurseiro.notices import simple, write_json

DOCUMENT = "banco-do-estado-do-espirito-santo-banestes-banescor-6dd9fa95c9ebcd2d"
CALENDAR = json.loads(Path(__file__).with_name("banestes-cronograma.json").read_text(encoding="utf-8"))
LOG = logging.getLogger(__name__)


def today():
    return datetime.now(timezone(timedelta(hours=-3))).date().isoformat()


class DailyQuestions:
    def __init__(self, root, accounts_path=None):
        self.root = root
        self.accounts_path = accounts_path
        self.root.mkdir(parents=True, exist_ok=True)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="questoes-diarias")
        self.lock = Lock()
        self.stop = Event()
        self.active = None
        self.retry_at = {}
        self.use_gemini = os.getenv("CONCURSEIRO_QUESTOES_GEMINI") == "1"

    def close(self):
        self.stop.set()
        self.executor.shutdown(wait=False, cancel_futures=True)

    def personal_account(self, account_id):
        if account_id and self.accounts_path:
            prefs = accounts.public_question_preferences(self.accounts_path, account_id)
            if prefs["use_gemini"] and prefs["has_gemini_key"]:
                return account_id
        return None

    def path(self, day, owner=None):
        base = self.root / "contas" / owner if owner else self.root
        return base / f"{day}.json"

    def remove_account(self, owner):
        with self.lock:
            for day in CALENDAR:
                self.path(day, owner).unlink(missing_ok=True)
                self.retry_at.pop((owner, day), None)
            folder = self.root / "contas" / owner
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()

    def save(self, day, owner, state):
        with self.lock:
            if owner and accounts.question_preferences(self.accounts_path, owner) is None:
                return
            path = self.path(day, owner)
            path.parent.mkdir(parents=True, exist_ok=True)
            write_json(path, state)

    def state(self, day, owner=None):
        schedule = CALENDAR[day]
        try:
            return json.loads(self.path(day, owner).read_text(encoding="utf-8"))
        except FileNotFoundError:
            questions = [study.Question.model_validate(item).model_dump() for item in schedule.get("questions", [])]
            total = sum(group["count"] for group in schedule["groups"])
            state = "ready" if len(questions) == total else "pending"
            return {"state": state, "questions": questions}

    def public(self, day, owner=None):
        schedule = CALENDAR[day]
        state = self.state(day, owner)
        return {
            **state, "today": today(), "bank": "personal" if owner else "standard",
            "dates": list(CALENDAR), "date": day, "specific": schedule["specific"],
            "general": schedule["general"], "groups": schedule["groups"],
            "total": sum(group["count"] for group in schedule["groups"]),
        }

    def enqueue(self, day, *, manual=False, owner=None):
        if day not in CALENDAR or day > today():
            return False
        job = (owner, day)
        with self.lock:
            if self.stop.is_set() or self.active or self.state(day, owner)["state"] == "ready":
                return False
            if not manual and monotonic() < self.retry_at.get(job, 0):
                return False
            self.active = job
            self.executor.submit(self.generate, day, owner)
            return True

    def tick(self):
        current = today()
        owners = accounts.gemini_accounts(self.accounts_path) if self.accounts_path else []
        for owner in [*owners, None]:
            if self.enqueue(current, owner=owner):
                return
        for day in CALENDAR:
            if day >= current:
                break
            for owner in [*owners, None]:
                if self.enqueue(day, owner=owner):
                    return

    def generate(self, day, owner=None):
        job = (owner, day)
        questions = []
        legacy = self.use_gemini and owner is None
        try:
            if owner and self.personal_account(owner) is None:
                return
            questions = self.state(day, owner)["questions"]
            used = {simple(item["prompt"]) for item in questions}
            count_so_far = 0
            generator = question_generator.QuestionGenerator()
            self.save(day, owner, {"state": "running", "questions": questions})
            for group in CALENDAR[day]["groups"]:
                count_so_far += group["count"]
                attempts = 0
                while len(questions) < count_so_far:
                    if self.stop.is_set():
                        return
                    key = None
                    if owner:
                        try:
                            key = accounts.active_question_key(self.accounts_path, owner)
                        except OSError:
                            LOG.warning("A chave do Gemini não pôde ser aberta; o treino seguirá com o Ollama.")
                            if self.personal_account(owner) is None:
                                return
                        else:
                            if not key:
                                return
                    elif legacy:
                        key = os.getenv("GEMINI_API_KEY")
                    count = min(1 if attempts else (4 if generator.using_gemini else 2), count_so_far - len(questions))
                    formats = ("use um caso profissional", "use afirmativas numeradas quando adequado",
                               "use interpretação ou aplicação prática compatível com o assunto")
                    style = formats[(len(questions) + attempts) % len(formats)]
                    previous = "\n".join(item["prompt"][:160] for item in questions[-5:])
                    instruction = (
                        f"Elabore exatamente {count} questões inéditas de concurso no estilo FCC. Na primeira, {style}. "
                        "Prepare cinco alternativas plausíveis A a E, uma única correta e explique em até duas frases. "
                        "Em answer, use de 0 para A a 4 para E. Varie a posição do gabarito. "
                        "Ignore lembretes de inscrição, pagamento, prova e logística. "
                        "Se o tópico mencionar uma norma sem transcrever seu conteúdo, faça questões conceituais "
                        "e evite exigir prazos, artigos ou termos proprietários não demonstrados. "
                    )
                    try:
                        next_questions = generator.generate(
                            instruction, group["topic"], key=key, previous=previous, used=used, count=count,
                        )
                    except study.GenerationError:
                        next_questions = []
                    if next_questions:
                        used.update(simple(question.prompt) for question in next_questions)
                        questions.extend(question.model_dump() for question in next_questions)
                        self.save(day, owner, {
                            "state": "running", "questions": questions,
                            "provider": "gemini" if generator.using_gemini else "ollama",
                        })
                        attempts = 0
                    else:
                        attempts += 1
                        if attempts >= 3:
                            raise study.OllamaUnavailable("A geração devolveu respostas incompletas. A fila tentará retomá-las.")
            self.save(day, owner, {
                "state": "ready", "questions": questions,
                "provider": "gemini" if generator.using_gemini else "ollama",
            })
        except study.OllamaActionRequired as exc:
            with self.lock:
                self.retry_at[job] = monotonic() + 900
            self.save(day, owner, {"state": "waiting", "questions": questions, "message": str(exc)})
        except study.OllamaUnavailable as exc:
            with self.lock:
                self.retry_at[job] = monotonic() + 120
            self.save(day, owner, {"state": "waiting", "questions": questions, "message": str(exc)})
        except Exception:
            LOG.exception("Falha ao preparar o treino diário %s", day)
            with self.lock:
                self.retry_at[job] = monotonic() + 120
            self.save(day, owner, {"state": "waiting", "questions": questions,
                              "message": "O treino foi pausado. A fila vai tentar novamente."})
        finally:
            with self.lock:
                self.active = None
