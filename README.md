# Kalpé Finance — Nkemtah Trésor

[![tests](https://github.com/testbruitage-pixel/kalpe-finance-nkemtah-tresor/actions/workflows/tests.yml/badge.svg)](https://github.com/testbruitage-pixel/kalpe-finance-nkemtah-tresor/actions/workflows/tests.yml)

Application web multi-utilisateurs qui importe des relevés **Wave, Orange Money et bancaires**
(formats simulés), classe chaque dépense par catégorie avec un **score de confiance**, **retient
les corrections** de l'utilisateur et **prévoit le budget du mois suivant**, avec alertes de plafond.

Projet individuel — 24 décembre 2026 → 3 janvier 2027 · rapport : [`docs/rapport.pdf`](docs/rapport.pdf)

| Tâche notée | Métrique | Résultat en validation |
|---|---|---|
| Catégorisation | F1 macro | **0,935** hors pli, GroupKFold 5 plis par utilisateur (baseline mots-clés : 0,815) |
| Correction apprise | taux d'apprentissage au rejeu | **0,991** |
| Prévision juillet 2026 | WAPE utilisateur × catégorie | **0,519** en moyenne sur avril, mai et juin 2026 |

## Installation et lancement — Docker Compose, 5 commandes

Prérequis : Git, Docker Desktop et l'archive `kalpe_datasets.zip` fournie.

```bash
git clone https://github.com/testbruitage-pixel/kalpe-finance-nkemtah-tresor.git && cd kalpe-finance-nkemtah-tresor
cp .env.example .env                      # puis remplacer les valeurs « change-me »
unzip /chemin/vers/kalpe_datasets.zip -d data/
docker compose up -d --build              # PostgreSQL 16 + application sur http://localhost:8000
docker compose exec app python -m app.seed_demo
```

Ouvrir <http://localhost:8000>. Lancer les tests : `docker compose exec app pytest`.

L'intégration continue (`.github/workflows/tests.yml`) rejoue ces étapes à chaque push : les
28 tests sur Python 3.12 + PostgreSQL 16, puis `docker compose up --wait` (sonde `/sante`) et
les tests dans le conteneur.

### Comptes de démonstration (créés par `seed_demo`)

| E-mail | Mot de passe | Données importées |
|---|---|---|
| `demo@kalpe.sn` | `kalpe-demo-2026` | les 4 relevés de U0601 (Wave ×2, Orange Money, banque) |
| `demo2@kalpe.sn` | `kalpe-demo-2026` | les 4 relevés de U0602 — pour montrer le cloisonnement |

Comptes fictifs sur des données simulées, qui n'existent que dans la base locale créée ci-dessus.

### Sans Docker

Python 3.11+ et PostgreSQL. Créer les bases `kalpe` et `kalpe_test`, renseigner `DATABASE_URL`,
`TEST_DATABASE_URL` et `SECRET_KEY` dans `.env`, puis :

```bash
python -m venv .venv && .venv\Scripts\activate       # Linux / macOS : source .venv/bin/activate
pip install -r requirements.txt
python -m app.seed_demo
uvicorn app.main:app --reload
pytest
```

## Où placer les données

L'archive n'est **pas** versionnée : `data/` est ignoré par Git, comme `.env`. Après
décompression dans `data/`, on doit avoir :

```
data/kalpe_datasets/transactions_train.csv
data/kalpe_datasets/transactions_test.csv
data/kalpe_datasets/exports_bruts/U0601_wave_2026T1.csv  …
```

Les tests n'en dépendent pas : ils utilisent de petits relevés fictifs écrits à la main
(`tests/fixtures/`).

## Reproduire le nettoyage, les modèles et les prédictions

```bash
pip install -r requirements-dev.txt
python -m ml.clean                   # audit chiffré + nettoyage          -> docs/resultats/audit.md
python -m ml.train_categorizer       # baseline, GroupKFold, modèle final -> models/categorizer.joblib
                                     #                                    -> predictions/categories_test.csv
python -m ml.replay_corrections      # rejeu chronologique                -> predictions/corrections_rejeu.csv
python -m ml.forecast_budget         # comparaison de 6 méthodes          -> predictions/budget_juillet_2026.csv
python notebooks/build_notebooks.py  # exploration et analyse d'erreurs (notebooks exécutés)
python docs/build_report.py          # docs/rapport.pdf à partir des résultats chiffrés
```

Graine fixée (`SEED = 42`, `ml/paths.py`). Le modèle entraîné est versionné dans `models/` :
l'application le charge au premier import, sans réentraînement.

## Architecture

```
relevé CSV ─► parseur (wave | orange_money | banque) ─► empreinte SHA-256 ─► déjà en base ? ─► ignoré (doublon)
                    │ lignes rejetées + motif                                     │ non
                    ▼                                                             ▼
              bilan d'import        mémoire de corrections de l'utilisateur ─► trouvée ? ─► catégorie corrigée
                                                                              │ non
                                                                              ▼
                                               modèle TF-IDF + SGD ─► catégorie + score de confiance
                                                                              │
                 PostgreSQL : transactions, corrections, budgets… ◄──────────┘
                                   │
                 tableau de bord · alertes de plafond · prévision du mois suivant
```

Les corrections passent **avant** le modèle : elles s'appliquent sans réentraînement, et
uniquement pour l'utilisateur qui les a faites.

| Dossier | Contenu |
|---|---|
| `app/` | FastAPI : `main.py` (routes), `services.py` (cas d'usage), `models.py` (schéma), `auth.py`, `templates/`, `static/` |
| `app/core/` | logique partagée app / ml : `importers.py`, `textnorm.py`, `features.py`, `categorizer.py`, `learning.py`, `forecast.py`, `assistant.py` (appel des modèles) |
| `app/assistant_tools.py` | outils de l'assistant : lecture des opérations, propositions d'actions, exécution après confirmation |
| `ml/` | `clean.py`, `baseline.py`, `train_categorizer.py`, `replay_corrections.py`, `forecast_budget.py` |
| `notebooks/` | `01_exploration.ipynb`, `02_analyse_erreurs.ipynb` |
| `tests/` | 28 tests pytest et relevés fictifs (`fixtures/`) |
| `.github/workflows/` | intégration continue : pytest + Docker Compose |
| `predictions/` | les 3 fichiers CSV notés |
| `docs/` | `rapport.pdf` et `resultats/` (audit, métriques JSON, matrice de confusion, figures) |

### Schéma PostgreSQL

| Table | Rôle | Contraintes |
|---|---|---|
| `users` | comptes | e-mail UNIQUE, mot de passe haché |
| `imports` / `import_rejets` | bilan de chaque fichier et lignes rejetées avec motif | FK `user_id`, FK `import_id` |
| `transactions` | opérations catégorisées | UNIQUE `(user_id, empreinte)`, INDEX `(user_id, date_heure)`, CHECK montant > 0, FK catégorie |
| `corrections` | mémoire des corrections | INDEX `(user_id, cle_commerce)` |
| `budgets` | plafonds mensuels | UNIQUE `(user_id, categorie)`, CHECK plafond > 0 |
| `assistant_actions` | actions proposées par l'assistant (ajout, modification, suppression, plafond) | FK `user_id`, CHECK type et statut, exécutées seulement après confirmation |
| `categories` | référentiel des 15 codes | clé primaire `code`, CHECK type |

## Exigences fonctionnelles — où les voir

| Réf. | Démonstration |
|---|---|
| EF1 | `/inscription`, `/connexion`, « Se déconnecter » ; bcrypt (`app/auth.py`) ; `/tableau-de-bord` sans session → redirection |
| EF2 | `/transactions/{id}` ou `/api/transactions/{id}` d'un autre utilisateur → **404** |
| EF3 | `/import` : les 40 fichiers de `exports_bruts/` s'importent tels quels ; lignes rejetées listées avec leur motif |
| EF4 | importer les deux fichiers Wave d'un utilisateur : mars n'est compté qu'une fois |
| EF5 | `/transactions` : catégorie, barre de confiance et origine (modèle / apprise / corrigée) ; bouton « Exporter en CSV » (filtres appliqués, ses opérations seulement) |
| EF6 | corriger une opération : les opérations de ce commerce suivent, pour cet utilisateur seulement |
| EF7 | `/prevision` : montant prévu par catégorie et total, limites expliquées |
| EF8 | `/tableau-de-bord` : filtres de période, dépenses par mois et catégorie, alertes ; `/budgets` |
| En plus | bouton « Assistant » : questions en langage courant, ajout / modification / suppression d'opérations et plafonds après confirmation |

## Assistant budgétaire (chatbot)

Le bouton « Assistant » (ou « Demander à l'assistant » dans le menu) ouvre un chat qui répond à
n'importe quelle question sur ses propres finances et peut agir sur les données, **toujours après
confirmation de l'utilisateur**.

- **Lecture complète** : le modèle reçoit le résumé chiffré et la liste des opérations de
  l'utilisateur (les 400 plus récentes) ; deux outils, `chercher_transactions` et `statistiques`,
  interrogent toute la base (filtres texte, catégorie, période, montant, sens) pour les totaux,
  maximums et classements exacts.
- **Actions** : `proposer_ajout`, `proposer_modification`, `proposer_suppression`,
  `proposer_plafond`. Une proposition est enregistrée dans la table `assistant_actions`
  (statut `en_attente`) et s'affiche dans une carte « Confirmer / Annuler » ; rien n'est modifié
  avant le clic sur Confirmer (`POST /api/assistant/actions/{id}`), une action ne peut être
  exécutée qu'une fois et seulement par son propriétaire. Une catégorie modifiée passe par la
  correction apprise (EF6).
- **Rapidité** : réponse diffusée mot à mot (`application/x-ndjson`), pas de second appel au
  modèle après une proposition d'action, conversation conservée d'une page à l'autre.
- **Fournisseurs** (API compatible OpenAI, `app/core/assistant.py`) : OpenAI (`OPENAI_API_KEY`,
  `gpt-4.1-mini`) s'il a du crédit, sinon Google Gemini (`GEMINI_API_KEY`,
  `gemini-3-flash-preview` puis `gemini-2.5-flash`). Un fournisseur qui répond 401, 403 ou 429
  est mis de côté 10 minutes. Sans clé, l'application fonctionne normalement et l'assistant
  affiche « non configuré ».
- **Confidentialité** : ni nom, ni e-mail, ni données d'un autre utilisateur ne sont envoyés
  (testé dans `tests/test_assistant.py`).
- **Mode vocal** : le bouton micro dicte la question (reconnaissance vocale du navigateur, en
  français) et la réponse est alors lue à voix haute ; le bouton haut-parleur active la lecture
  de toutes les réponses. Chrome et Edge ; bouton masqué ailleurs (Firefox).
- **Consignes** : aucun conseil de placement ou de crédit (hors périmètre du cahier des charges).

## Interface

Logo « arbre à pièces » (baobab dont les branches portent des pièces, `app/static/img/`),
motifs géométriques inspirés du wax et du bogolan, icônes SVG, transitions entre les pages
(View Transitions), pages préchargées au survol des liens (Speculation Rules), apparition
progressive des cartes et compteurs animés ; animations désactivées si le système demande
moins de mouvement.

## Sécurité

bcrypt (coût 12) · session signée par `SECRET_KEY` · jeton CSRF sur chaque formulaire · requêtes
paramétrées via SQLAlchemy · imports limités à 2 Mo · clés OpenAI et Gemini lues dans `.env`, jamais envoyées au navigateur · secrets uniquement dans `.env` (ignoré),
`.env.example` fourni · aucune donnée réelle dans le dépôt.

## Déclaration des outils d'IA

| Outil | Usage | Parties concernées |
|---|---|---|
| Claude Code (Anthropic, modèle Claude Opus) | assistant de programmation et de rédaction : propositions de code, relecture, documentation | application FastAPI et gabarits, parseurs, scripts `ml/`, tests, notebooks, README, mise en forme du rapport, logo et motifs de l'interface |
| Google Gemini et OpenAI (API) | fonctionnalité de l'application : réponses et propositions d'actions de l'assistant budgétaire | `app/core/assistant.py`, `app/assistant_tools.py` (aucun rôle dans la catégorisation, le rejeu ou la prévision notés) |

J'ai vérifié et validé les choix (traitement de chaque anomalie, validation par utilisateur,
modèles, seuils) et je suis en mesure d'expliquer et de modifier chaque ligne du code.
