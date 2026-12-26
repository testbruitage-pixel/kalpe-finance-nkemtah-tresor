from __future__ import annotations

import csv
import io
import json
import math
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.middleware.sessions import SessionMiddleware

from app import assistant_tools, auth, config, services
from app.core import assistant
from app.core.importers import FormatInconnu
from app.core.textnorm import CATEGORIES, CATEGORIES_DEPENSE
from app.db import SessionLocal, get_db
from app.init_db import init_db
from app.models import AssistantAction, StatementImport, Transaction, User
from app.ui import CATEGORY_UI, fcfa

BASE = Path(__file__).resolve().parent
PAGE_SIZE = 50

@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Kalpé Finance", docs_url="/api/docs", redoc_url=None, lifespan=lifespan)
app.add_middleware(SessionMiddleware, secret_key=config.SECRET_KEY, session_cookie="kalpe_session",
                   same_site="lax", https_only=False, max_age=60 * 60 * 8)
app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
templates = Jinja2Templates(directory=BASE / "templates")
templates.env.filters["fcfa"] = fcfa
templates.env.globals["CAT"] = CATEGORY_UI


def render(request: Request, name: str, user: User | None = None, status_code: int = 200, **ctx):
    ctx.update(request=request, user=user, csrf=auth.csrf_token(request), page=name.split(".")[0])
    return templates.TemplateResponse(request, name, ctx, status_code=status_code)


@app.exception_handler(auth.LoginRequired)
async def redirect_to_login(request: Request, exc: auth.LoginRequired):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "Authentification requise"}, status_code=401)
    return RedirectResponse(f"/connexion?suivant={request.url.path}", status_code=303)


@app.get("/sante", include_in_schema=False)
def health(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"statut": "ok"}


@app.get("/", include_in_schema=False)
def home(user: User | None = Depends(auth.current_user_optional)):
    return RedirectResponse("/tableau-de-bord" if user else "/connexion", status_code=303)


@app.get("/inscription", response_class=HTMLResponse)
def signup_form(request: Request):
    return render(request, "inscription.html")


@app.post("/inscription", response_class=HTMLResponse)
def signup(request: Request, nom: str = Form(...), email: str = Form(...), mot_de_passe: str = Form(...),
           csrf: str = Form(""), db: Session = Depends(get_db)):
    auth.check_csrf(request, csrf)
    email = email.strip().lower()
    error = None
    if len(mot_de_passe) < auth.MIN_PASSWORD_LENGTH:
        error = f"Le mot de passe doit contenir au moins {auth.MIN_PASSWORD_LENGTH} caractères."
    elif "@" not in email:
        error = "Adresse e-mail invalide."
    if error is None:
        user = User(nom=nom.strip()[:100] or email, email=email, password_hash=auth.hash_password(mot_de_passe))
        db.add(user)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            error = "Un compte existe déjà avec cette adresse."
    if error:
        return render(request, "inscription.html", error=error, nom=nom, email=email, status_code=400)
    auth.login(request, user)
    return RedirectResponse("/import", status_code=303)


@app.get("/connexion", response_class=HTMLResponse)
def login_form(request: Request, suivant: str = "/tableau-de-bord"):
    return render(request, "connexion.html", suivant=suivant)


@app.post("/connexion", response_class=HTMLResponse)
def login(request: Request, email: str = Form(...), mot_de_passe: str = Form(...), suivant: str = Form("/"),
          csrf: str = Form(""), db: Session = Depends(get_db)):
    auth.check_csrf(request, csrf)
    user = auth.authenticate(db, email, mot_de_passe)
    if user is None:
        return render(request, "connexion.html", error="E-mail ou mot de passe incorrect.", email=email,
                      suivant=suivant, status_code=401)
    auth.login(request, user)
    target = suivant if suivant.startswith("/") and not suivant.startswith("//") else "/"
    return RedirectResponse(target, status_code=303)


@app.post("/deconnexion")
def logout(request: Request, csrf: str = Form("")):
    auth.check_csrf(request, csrf)
    auth.logout(request)
    return RedirectResponse("/connexion", status_code=303)


@app.get("/import", response_class=HTMLResponse)
def import_form(request: Request, user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    history = db.execute(select(StatementImport).where(StatementImport.user_id == user.id)
                         .order_by(StatementImport.id.desc()).limit(20)).scalars().all()
    return render(request, "import.html", user, history=history)


@app.post("/import", response_class=HTMLResponse)
async def import_files(request: Request, fichiers: list[UploadFile] = File(...), csrf: str = Form(""),
                       user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    auth.check_csrf(request, csrf)
    results, errors = [], []
    for upload in fichiers:
        data = await upload.read(config.MAX_UPLOAD_BYTES + 1)
        if len(data) > config.MAX_UPLOAD_BYTES:
            errors.append(f"{upload.filename} : fichier trop volumineux (2 Mo maximum).")
            continue
        try:
            results.append(services.import_statement(db, user, upload.filename or "releve.csv", data))
        except FormatInconnu as exc:
            db.rollback()
            errors.append(f"{upload.filename} : {exc}")
    history = db.execute(select(StatementImport).where(StatementImport.user_id == user.id)
                         .order_by(StatementImport.id.desc()).limit(20)).scalars().all()
    return render(request, "import.html", user, results=results, errors=errors, history=history)


@app.get("/imports/{import_id}", response_class=HTMLResponse)
def import_detail(request: Request, import_id: int, user: User = Depends(auth.current_user),
                  db: Session = Depends(get_db)):
    record = db.execute(select(StatementImport).where(StatementImport.id == import_id,
                                                      StatementImport.user_id == user.id)).scalar_one_or_none()
    if record is None:
        raise HTTPException(404, "Import introuvable")
    return render(request, "import_detail.html", user, record=record)


def filtered_transactions(user: User, categorie: str, q: str, origine: str):
    query = select(Transaction).where(Transaction.user_id == user.id)
    if categorie in CATEGORIES:
        query = query.where(Transaction.categorie == categorie)
    if origine in {"modele", "correction", "manuel"}:
        query = query.where(Transaction.origine_categorie == origine)
    if q.strip():
        like = f"%{q.strip()}%"
        query = query.where(or_(Transaction.libelle.ilike(like), Transaction.cle_commerce.ilike(like)))
    return query


@app.get("/transactions", response_class=HTMLResponse)
def transactions(request: Request, categorie: str = "", q: str = "", origine: str = "", page: int = 1,
                 user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    query = filtered_transactions(user, categorie, q, origine)
    total = db.execute(select(func.count()).select_from(query.subquery())).scalar_one()
    pages = max(1, math.ceil(total / PAGE_SIZE))
    page = min(max(page, 1), pages)
    rows = db.execute(query.order_by(Transaction.date_heure.desc(), Transaction.id.desc())
                      .offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)).scalars().all()
    return render(request, "transactions.html", user, rows=rows, total=total, page_num=page, pages=pages,
                  categorie=categorie, q=q, origine=origine, categories=CATEGORIES)


@app.get("/transactions/export.csv")
def transactions_export(categorie: str = "", q: str = "", origine: str = "",
                        user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    rows = db.execute(filtered_transactions(user, categorie, q, origine)
                      .order_by(Transaction.date_heure, Transaction.id)).scalars()
    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\n")
    writer.writerow(["date_heure", "source", "type_operation", "libelle", "sens", "montant_fcfa",
                     "categorie", "confiance", "origine_categorie"])
    for t in rows:
        writer.writerow([t.date_heure.isoformat(sep=" "), t.source, t.type_operation, t.libelle, t.sens,
                         t.montant_fcfa, t.categorie, f"{t.confiance:.4f}", t.origine_categorie])
    return Response("﻿" +buffer.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="kalpe_transactions.csv"'})


@app.get("/transactions/{transaction_id}", response_class=HTMLResponse)
def transaction_detail(request: Request, transaction_id: int, user: User = Depends(auth.current_user),
                       db: Session = Depends(get_db)):
    tx = services.get_user_transaction(db, user, transaction_id)
    if tx is None:
        raise HTTPException(404, "Transaction introuvable")
    same_merchant = db.execute(select(Transaction).where(
        Transaction.user_id == user.id, Transaction.cle_commerce == tx.cle_commerce, Transaction.id != tx.id)
        .order_by(Transaction.date_heure.desc()).limit(10)).scalars().all()
    return render(request, "transaction.html", user, tx=tx, same_merchant=same_merchant, categories=CATEGORIES,
                  updated=request.query_params.get("maj"))


@app.post("/transactions/{transaction_id}/categorie")
def transaction_correct(request: Request, transaction_id: int, categorie: str = Form(...), csrf: str = Form(""),
                        user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    auth.check_csrf(request, csrf)
    tx = services.get_user_transaction(db, user, transaction_id)
    if tx is None:
        raise HTTPException(404, "Transaction introuvable")
    try:
        updated = services.correct_transaction(db, user, tx, categorie)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return RedirectResponse(f"/transactions/{transaction_id}?maj={updated}", status_code=303)


@app.get("/api/transactions/{transaction_id}")
def api_transaction(transaction_id: int, user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    tx = services.get_user_transaction(db, user, transaction_id)
    if tx is None:
        raise HTTPException(404, "Transaction introuvable")
    return {"id": tx.id, "date_heure": tx.date_heure.isoformat(), "libelle": tx.libelle, "source": tx.source,
            "type_operation": tx.type_operation, "montant_fcfa": tx.montant_fcfa, "sens": tx.sens,
            "categorie": tx.categorie, "confiance": tx.confiance, "origine_categorie": tx.origine_categorie}


@app.get("/tableau-de-bord", response_class=HTMLResponse)
def dashboard(request: Request, debut: str = "", fin: str = "", user: User = Depends(auth.current_user),
              db: Session = Depends(get_db)):
    months = services.user_months(db, user)
    if not months:
        return render(request, "dashboard.html", user, empty=True)
    debut = debut if debut in months else months[max(0, len(months) - 6)]
    fin = fin if fin in months and fin >= debut else months[-1]
    df = services.spending_frame(db, user, services.Period.from_months(debut, fin))
    debits = df[(df.sens == "debit") & df.categorie.isin(CATEGORIES_DEPENSE)]
    selected = [m for m in months if debut <= m <= fin]

    by_month = debits.groupby("mois").montant_fcfa.sum().reindex(selected, fill_value=0)
    by_cat = debits.groupby("categorie").montant_fcfa.sum().sort_values(ascending=False)
    stacked = (debits.groupby(["mois", "categorie"]).montant_fcfa.sum().unstack("categorie")
               .reindex(index=selected).fillna(0))
    income = df[df.sens == "credit"].montant_fcfa.sum()
    target, forecast = services.forecast_next_month(db, user)
    status = services.budget_status(db, user, fin, forecast if fin == months[-1] else None)
    alerts = sorted((s for s in status if s["niveau"] in {"depasse", "risque"}),
                    key=lambda s: (s["niveau"] != "depasse", -(s["depense"] - s["plafond"])))

    return render(request, "dashboard.html", user, empty=False, months=months, debut=debut, fin=fin,
                  total=int(debits.montant_fcfa.sum()), income=int(income),
                  n_tx=int(len(df)), monthly_avg=int(by_month.mean()) if len(by_month) else 0,
                  chart_months=list(by_month.index), chart_values=[int(v) for v in by_month.values],
                  chart_stacked={c: [int(v) for v in stacked[c].values] for c in stacked.columns},
                  by_cat=[(c, int(v)) for c, v in by_cat.items()], status=status, alerts=alerts,
                  forecast_month=target, forecast_total=int(forecast.sum()) if len(forecast) else 0)


@app.get("/prevision", response_class=HTMLResponse)
def forecast_page(request: Request, user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    target, forecast = services.forecast_next_month(db, user)
    months = services.user_months(db, user)
    budgets = {s["categorie"]: s["plafond"] for s in services.budget_status(db, user, months[-1])} if months else {}
    history = []
    if months:
        df = services.spending_frame(db, user)
        debits = df[(df.sens == "debit") & df.categorie.isin(CATEGORIES_DEPENSE)]
        history = debits.groupby(["categorie", "mois"]).montant_fcfa.sum().unstack("mois").reindex(
            index=CATEGORIES_DEPENSE, columns=months[-6:]).fillna(0)
    rows = [{"categorie": c, "prevu": int(forecast.get(c, 0)), "plafond": budgets.get(c),
             "historique": [int(v) for v in history.loc[c].values] if len(history) else []}
            for c in CATEGORIES_DEPENSE] if target else []
    rows.sort(key=lambda r: -r["prevu"])
    n_over = sum(1 for r in rows if r["plafond"] and r["prevu"] > r["plafond"])
    return render(request, "prevision.html", user, target=target, rows=rows, n_over=n_over,
                  total=sum(r["prevu"] for r in rows), history_months=months[-6:], n_months=len(months))


@app.get("/budgets", response_class=HTMLResponse)
def budgets_page(request: Request, user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    months = services.user_months(db, user)
    status = services.budget_status(db, user, months[-1]) if months else [
        {"categorie": c, "plafond": None, "depense": 0, "projection": 0, "niveau": "sans_plafond", "ratio": None}
        for c in CATEGORIES_DEPENSE]
    return render(request, "budgets.html", user, status=status, month=months[-1] if months else None)


@app.post("/budgets")
async def budgets_save(request: Request, user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    form = await request.form()
    auth.check_csrf(request, str(form.get("csrf", "")))
    for cat in CATEGORIES_DEPENSE:
        raw = str(form.get(f"plafond_{cat}", "")).replace(" ", "").strip()
        if raw and not raw.isdigit():
            raise HTTPException(400, f"Plafond invalide pour {cat}")
        services.set_budget(db, user, cat, int(raw) if raw else None)
    return RedirectResponse("/budgets?ok=1", status_code=303)


class AssistantQuestion(BaseModel):
    question: str = Field(max_length=assistant.MAX_QUESTION)
    historique: list[dict] = Field(default_factory=list, max_length=40)
    csrf: str = ""


class AssistantDecision(BaseModel):
    decision: str = Field(pattern="^(confirmer|annuler)$")
    csrf: str = ""


def ndjson(event: dict) -> str:
    return json.dumps(event, ensure_ascii=False) + "\n"


@app.post("/api/assistant")
def assistant_reply(request: Request, body: AssistantQuestion, user: User = Depends(auth.current_user)):
    auth.check_csrf(request, body.csrf)
    question = body.question.strip()
    if not question:
        raise HTTPException(400, "Question vide")
    user_id = user.id

    def events():
        with SessionLocal() as db:
            owner = db.get(User, user_id)
            toolbox = assistant_tools.Toolbox(db, owner)
            messages = assistant.build_messages(assistant_tools.system_prompt(db, owner), body.historique, question)
            sent = 0
            try:
                for kind, value in assistant.converse(messages, assistant_tools.TOOLS, toolbox.run,
                                                     assistant_tools.closing_message):
                    if kind == "delta":
                        yield ndjson({"t": "texte", "v": value})
                    else:
                        yield ndjson({"t": "outil", "v": value})
                    for action in toolbox.actions[sent:]:
                        yield ndjson({"t": "action", "id": action.id, "type": action.type, "resume": action.resume})
                    sent = len(toolbox.actions)
            except assistant.AssistantUnavailable as exc:
                yield ndjson({"t": "erreur", "v": str(exc)})
            yield ndjson({"t": "fin"})

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.post("/api/assistant/actions/{action_id}")
def assistant_decide(request: Request, action_id: str, body: AssistantDecision,
                     user: User = Depends(auth.current_user), db: Session = Depends(get_db)):
    auth.check_csrf(request, body.csrf)
    action = db.execute(select(AssistantAction).where(AssistantAction.id == action_id,
                                                      AssistantAction.user_id == user.id)).scalar_one_or_none()
    if action is None:
        raise HTTPException(404, "Action introuvable")
    if action.statut != "en_attente":
        raise HTTPException(409, "Cette action a déjà été traitée")
    if body.decision == "annuler":
        action.statut = "annulee"
        db.commit()
        return {"statut": "annulee", "message": "Action annulée, rien n'a été modifié."}
    try:
        message = assistant_tools.execute_action(db, user, action)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc))
    action.statut = "confirmee"
    db.commit()
    return {"statut": "confirmee", "message": message}


@app.exception_handler(404)
async def not_found(request: Request, exc):
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": getattr(exc, "detail", "Introuvable")}, status_code=404)
    return templates.TemplateResponse(request, "erreur.html", {
        "request": request, "user": None, "code": 404, "page": "erreur",
        "message": getattr(exc, "detail", "Page introuvable")}, status_code=404)
