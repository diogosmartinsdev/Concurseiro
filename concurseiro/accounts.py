import argparse
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import sys
import time
from collections import defaultdict, deque
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from threading import BoundedSemaphore, Lock

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from concurseiro import local_key

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "data" / "contas.sqlite3"
LEGAL_VERSION = "2026-12-01-local-1"
COOKIE = "concurseiro_session"
SESSION_SECONDS = 12 * 3600
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+", re.ASCII)
PASSWORD_SLOTS = BoundedSemaphore(2)


def email_address(value):
    email = value.strip().lower()
    if len(email) > 254 or not email.isascii() or not EMAIL.fullmatch(email):
        raise ValueError("Informe um e-mail válido.")
    return email


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, value):
        return email_address(value)


class Registration(Login):
    name: str = Field(min_length=2, max_length=80)
    accepted_version: str = Field(max_length=50)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value):
        value = " ".join(value.split())
        if len(value) < 2 or not value.isprintable():
            raise ValueError("Informe um nome válido.")
        return value


class Confirmation(BaseModel):
    password: str = Field(min_length=1, max_length=128)


def connect(path):
    db = sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA secure_delete = ON")
    return db


def initialize(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                role TEXT NOT NULL CHECK(role IN ('student', 'admin')),
                salt BLOB NOT NULL,
                password_hash BLOB NOT NULL,
                accepted_version TEXT,
                accepted_at TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash BLOB PRIMARY KEY,
                account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                expires INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS session_expiry ON sessions(expires);
            CREATE TABLE IF NOT EXISTS question_preferences (
                account_id TEXT PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
                use_gemini INTEGER NOT NULL CHECK(use_gemini IN (0, 1)),
                gemini_api_key BLOB
            );
        """)



class QuestionPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    use_gemini: bool


def question_preferences(path, account_id):
    with closing(connect(path)) as db:
        return db.execute(
            "SELECT use_gemini, gemini_api_key FROM question_preferences WHERE account_id=?",
            (account_id,),
        ).fetchone()


def public_question_preferences(path, account_id):
    row = question_preferences(path, account_id)
    return {"use_gemini": bool(row and row["use_gemini"]),
            "has_gemini_key": bool(row and row["gemini_api_key"])}


def gemini_accounts(path):
    with closing(connect(path)) as db:
        return [row[0] for row in db.execute(
            "SELECT account_id FROM question_preferences WHERE use_gemini=1 AND gemini_api_key IS NOT NULL ORDER BY account_id"
        )]


def active_question_key(path, account_id):
    row = question_preferences(path, account_id)
    if row and row["use_gemini"] and row["gemini_api_key"]:
        return local_key.decrypt(row["gemini_api_key"])
    return None


def save_question_preferences(path, account_id, payload):
    with closing(connect(path)) as db, db:
        db.execute(
            """INSERT INTO question_preferences(account_id,use_gemini) VALUES(?,?)
               ON CONFLICT(account_id) DO UPDATE SET use_gemini=excluded.use_gemini""",
            (account_id, int(payload.use_gemini)),
        )
    return public_question_preferences(path, account_id)


def set_question_key(path, email, key):
    normalized = email_address(email)
    if key is not None:
        key = key.strip()
        if not key or len(key) > 300 or not key.isascii() or not key.isprintable() or " " in key:
            raise ValueError("Confira a chave da API do Gemini.")
        key = local_key.encrypt(key)
    with closing(connect(path)) as db, db:
        row = db.execute("SELECT id FROM accounts WHERE email=?", (normalized,)).fetchone()
        if not row:
            raise ValueError("Conta não encontrada. Confira o e-mail cadastrado no Concurseiro.")
        if key is None:
            db.execute(
                "UPDATE question_preferences SET gemini_api_key=NULL, use_gemini=0 WHERE account_id=?",
                (row["id"],),
            )
        else:
            db.execute(
                """INSERT INTO question_preferences(account_id,use_gemini,gemini_api_key) VALUES(?,1,?)
                   ON CONFLICT(account_id) DO UPDATE SET gemini_api_key=excluded.gemini_api_key""",
                (row["id"], key),
            )


def hash_password(password, salt):
    with PASSWORD_SLOTS:
        return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64*1024*1024)


def create_account(path, payload, role):
    salt = secrets.token_bytes(16)
    password_hash = hash_password(payload.password, salt)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    version = payload.accepted_version if role == "student" else None
    account_id = secrets.token_hex(16)
    with closing(connect(path)) as db, db:
        db.execute(
            """INSERT INTO accounts(id,name,email,role,salt,password_hash,accepted_version,accepted_at,created_at)
            VALUES (?,?,?,?,?,?,?,?,?)""",
            (account_id,payload.name,payload.email,role,salt,password_hash,version,now if version else None,now),
        )
    return {"id": account_id, "name": payload.name, "email": payload.email, "role": role}


def account_for_password(path, email, password):
    with closing(connect(path)) as db:
        row = db.execute("SELECT * FROM accounts WHERE email=?", (email,)).fetchone()
    computed = hash_password(password, row["salt"] if row else b"\0" * 16)
    if row and hmac.compare_digest(computed, row["password_hash"]):
        return {field: row[field] for field in ("id", "name", "email", "role")}


def token_digest(token):
    return hashlib.sha256(token.encode()).digest()


def session_account(path, token):
    if not token or len(token) != 43:
        return None
    with closing(connect(path)) as db:
        row = db.execute(
            """SELECT a.id,a.name,a.email,a.role FROM accounts AS a
            JOIN sessions AS s ON s.account_id=a.id WHERE s.token_hash=? AND s.expires>?""",
            (token_digest(token), int(time.time())),
        ).fetchone()
    return dict(row) if row else None


def issue_session(path, account_id, old_token, req, response):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    with closing(connect(path)) as db, db:
        db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
        if old_token and len(old_token) == 43:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (token_digest(old_token),))
        db.execute("INSERT INTO sessions VALUES (?,?,?)", (token_digest(token), account_id, now + SESSION_SECONDS))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, samesite="strict",
                        secure=req.url.scheme == "https" or os.getenv("CONCURSEIRO_SECURE_COOKIES") == "1")


def require_admin(req):
    if not req.state.account or req.state.account["role"] != "admin":
        raise HTTPException(403, "Área exclusiva do administrador.")


def register_routes(app, path, remove_question_bank=None):
    attempts = defaultdict(deque)
    lock = Lock()

    def limit(req, operation, maximum):
        host = req.client.host if req.client else "local"
        key = (operation, host)
        now = time.monotonic()
        with lock:
            for stale in list(attempts):
                if not attempts[stale] or attempts[stale][-1] <= now - 300:
                    del attempts[stale]
            if key not in attempts and len(attempts) >= 2048:
                raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos.")
            history = attempts[key]
            while history and history[0] <= now - 300:
                history.popleft()
            if len(history) >= maximum:
                raise HTTPException(429, "Muitas tentativas. Aguarde alguns minutos.")
            history.append(now)

    @app.get("/api/legal")
    def legal():
        return {
            "version": LEGAL_VERSION,
            "operator": os.getenv("CONCURSEIRO_RESPONSAVEL", "Responsável pela instalação local"),
            "contact": os.getenv("CONCURSEIRO_CONTATO_PRIVACIDADE", ""),
        }

    @app.get("/api/auth/session")
    def session(req: Request):
        return {"account": req.state.account}

    @app.post("/api/auth/register", status_code=201)
    def register(payload: Registration, req: Request, response: Response):
        limit(req, "register", 6)
        if payload.accepted_version != LEGAL_VERSION:
            raise HTTPException(409, "Confirme os termos de uso e a leitura do aviso de privacidade.")
        try:
            account = create_account(path, payload, "student")
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "Este e-mail já tem cadastro.") from exc
        issue_session(path, account["id"], req.cookies.get(COOKIE), req, response)
        return {"account": account}

    @app.post("/api/auth/login")
    def login(payload: Login, req: Request, response: Response):
        limit(req, "login", 12)
        account = account_for_password(path, payload.email, payload.password)
        if account is None:
            raise HTTPException(401, "E-mail ou senha inválidos.")
        issue_session(path, account["id"], req.cookies.get(COOKIE), req, response)
        return {"account": account}

    @app.post("/api/auth/logout")
    def logout(req: Request, response: Response):
        token = req.cookies.get(COOKIE)
        if token and len(token) == 43:
            with closing(connect(path)) as db, db:
                db.execute("DELETE FROM sessions WHERE token_hash=?", (token_digest(token),))
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.get("/api/auth/question-preferences")
    def get_question_preferences(req: Request):
        return public_question_preferences(path, req.state.account["id"])

    @app.post("/api/auth/question-preferences")
    def update_question_preferences(payload: QuestionPreferences, req: Request):
        limit(req, "question-preferences", 20)
        return save_question_preferences(path, req.state.account["id"], payload)

    @app.get("/api/auth/export")
    def export(req: Request):
        with closing(connect(path)) as db:
            row = db.execute(
                """SELECT id,name,email,role,accepted_version,accepted_at,created_at
                FROM accounts WHERE id=?""", (req.state.account["id"],),
            ).fetchone()
        if not row:
            raise HTTPException(404, "Conta não encontrada.")
        return {"account": dict(row)}

    @app.post("/api/auth/delete")
    def delete(payload: Confirmation, req: Request, response: Response):
        limit(req, "delete", 6)
        current = req.state.account
        if current["role"] != "student":
            raise HTTPException(403, "Solicite a exclusão da conta administrativa ao responsável local.")
        if not account_for_password(path, current["email"], payload.password):
            raise HTTPException(401, "Senha incorreta.")
        with closing(connect(path)) as db, db:
            db.execute("DELETE FROM accounts WHERE id=?", (current["id"],))
        if remove_question_bank:
            remove_question_bank(current["id"])
        response.delete_cookie(COOKIE)
        return {"ok": True}


def main():
    parser = argparse.ArgumentParser(description="Criar administrador na instalação local.")
    parser.add_argument("--name")
    parser.add_argument("--email", required=True)
    gemini = parser.add_mutually_exclusive_group()
    gemini.add_argument("--configurar-gemini", action="store_true")
    gemini.add_argument("--remover-gemini", action="store_true")
    args = parser.parse_args()
    if args.configurar_gemini or args.remover_gemini:
        try:
            initialize(DEFAULT_DB)
            set_question_key(DEFAULT_DB, args.email, sys.stdin.read() if args.configurar_gemini else None)
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
        except OSError:
            raise SystemExit("O Windows não conseguiu proteger a chave neste perfil.") from None
        print("Chave do Gemini removida." if args.remover_gemini else "Chave do Gemini guardada no servidor.")
        return
    if not args.name:
        parser.error("--name é obrigatório ao criar um administrador.")
    try:
        payload = Registration(name=args.name, email=args.email,
                               password=sys.stdin.read().rstrip("\r\n"), accepted_version=LEGAL_VERSION)
        if len(payload.password) < 12:
            raise ValueError("Senha administrativa muito curta.")
        initialize(DEFAULT_DB)
        create_account(DEFAULT_DB, payload, "admin")
    except ValueError:
        raise SystemExit("Informe nome, e-mail válido e senha com 12 a 128 caracteres.")
    except sqlite3.IntegrityError:
        raise SystemExit("Já existe uma conta com esse e-mail. Use outro e-mail para o administrador.")
    print("Administrador criado. Entre com este e-mail no Concurseiro.")


if __name__ == "__main__":
    main()
