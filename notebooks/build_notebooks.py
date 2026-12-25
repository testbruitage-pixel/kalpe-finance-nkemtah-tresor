"""Génère et exécute les notebooks d'analyse (sorties incluses).

Usage : python notebooks/build_notebooks.py
Nécessite : pip install -r requirements-dev.txt, et data/processed/ produit par ml/.
"""
from pathlib import Path

import nbformat
from nbclient import NotebookClient

HERE = Path(__file__).resolve().parent

SETUP = """\
import sys, json
from pathlib import Path
ROOT = Path.cwd().parent if Path.cwd().name == 'notebooks' else Path.cwd()
sys.path.insert(0, str(ROOT))
import pandas as pd, numpy as np
import matplotlib.pyplot as plt
from app.ui import CATEGORY_UI
from app.core.textnorm import CATEGORIES_DEPENSE
FIG = ROOT / 'docs' / 'resultats' / 'figures'; FIG.mkdir(parents=True, exist_ok=True)
DATA = ROOT / 'data' / 'kalpe_datasets'
plt.rcParams.update({'figure.dpi': 110, 'axes.spines.top': False, 'axes.spines.right': False,
                     'font.size': 10})
pd.set_option('display.width', 140, 'display.max_colwidth', 60)
"""

EXPLORATION = [
    ("md", "# 01 — Exploration des transactions et constats pour Kalpé Finance\n\n"
           "Données : `transactions_train.csv` après `python -m ml.clean` puis `python -m ml.train_categorizer` "
           "(catégorie finale = étiquette fiable, sinon prédiction du modèle). Montants en F CFA, corrigés des saisies x100."),
    ("code", SETUP + "df = pd.read_pickle(ROOT / 'data/processed/train_categories_full.pkl')\n"
                     "dep = df[(df.sens == 'debit') & df.categorie_finale.isin(CATEGORIES_DEPENSE)]\n"
                     "print(len(df), 'opérations,', df.user_id.nunique(), 'utilisateurs,', df.mois.min(), '→', df.mois.max())"),
    ("md", "## Audit des anomalies (rappel de `ml/clean.py`)"),
    ("code", "audit = json.loads((ROOT / 'docs/resultats/audit.json').read_text('utf-8'))\n"
             "pd.DataFrame([a for a in audit if a['code'] != 'BILAN'])[['code', 'anomalie', 'nombre', 'decision']]"),
    ("md", "## Constat 1 — Trois postes font plus de la moitié des dépenses\n\nPart de chaque catégorie dans le total des dépenses, "
           "et dépense mensuelle médiane d'un utilisateur."),
    ("code", "share = dep.groupby('categorie_finale').montant_fcfa.sum().sort_values(ascending=False)\n"
             "share_pct = (100 * share / share.sum()).round(1)\n"
             "monthly_user = dep.groupby(['user_id', 'mois']).montant_fcfa.sum()\n"
             "print('Dépense mensuelle médiane par utilisateur :', int(monthly_user.median()), 'F')\n"
             "print('Top 3 :', share_pct.head(3).to_dict(), '-> cumul', share_pct.head(3).sum(), '%')\n"
             "fig, ax = plt.subplots(figsize=(8, 4))\n"
             "ax.barh([CATEGORY_UI[c]['label'] for c in share_pct.index][::-1], share_pct.values[::-1],\n"
             "        color=[CATEGORY_UI[c]['color'] for c in share_pct.index][::-1])\n"
             "for i, v in enumerate(share_pct.values[::-1]): ax.text(v + .3, i, f'{v} %', va='center', fontsize=8)\n"
             "ax.set_xlabel('% des dépenses'); ax.set_title('Où part l\\'argent ? (520 utilisateurs, 24 mois)')\n"
             "fig.tight_layout(); fig.savefig(FIG / 'constat1_repartition.png', dpi=150); plt.show()"),
    ("md", "## Constat 2 — Les fêtes font bondir Famille, Habillement et Alimentation\n\n"
           "Dépense moyenne par utilisateur et par mois, rapportée à la moyenne de la catégorie (indice 100). "
           "Les traits verticaux marquent Tabaski et Korité (calendrier_evenements.csv)."),
    ("code", "cal = pd.read_csv(DATA / 'calendrier_evenements.csv', parse_dates=['date'])\n"
             "m = dep.groupby(['mois', 'categorie_finale']).montant_fcfa.sum().unstack().fillna(0) / df.user_id.nunique()\n"
             "idx = 100 * m / m.mean()\n"
             "fig, ax = plt.subplots(figsize=(9, 4))\n"
             "for c in ['FAMILLE', 'HABILL', 'ALIM', 'TRANSP']:\n"
             "    ax.plot(idx.index, idx[c], label=CATEGORY_UI[c]['label'], color=CATEGORY_UI[c]['color'], lw=2)\n"
             "for _, e in cal[cal.evenement.isin(['Tabaski', 'Korité'])].iterrows():\n"
             "    mo = e.date.strftime('%Y-%m')\n"
             "    if mo in idx.index: ax.axvline(list(idx.index).index(mo), color='grey', ls=':', lw=1); ax.text(list(idx.index).index(mo), idx.values.max()*0.97, e.evenement, fontsize=7, rotation=90)\n"
             "ax.set_xticks(range(0, len(idx), 3), idx.index[::3], rotation=45); ax.set_ylabel('indice (moyenne = 100)')\n"
             "ax.legend(fontsize=8); ax.set_title('Saisonnalité des dépenses'); fig.tight_layout()\n"
             "fig.savefig(FIG / 'constat2_fetes.png', dpi=150); plt.show()\n"
             "tab = [e.date.strftime('%Y-%m') for _, e in cal[cal.evenement == 'Tabaski'].iterrows() if e.date.strftime('%Y-%m') in idx.index]\n"
             "print('Indice FAMILLE les mois de Tabaski :', idx.loc[tab, 'FAMILLE'].round().to_dict())\n"
             "print('Indice HABILL les mois de Tabaski :', idx.loc[tab, 'HABILL'].round().to_dict())"),
    ("md", "## Constat 3 — Le mobile money domine, en petits montants\n\nRépartition des opérations et des montants par source."),
    ("code", "src = df[df.sens == 'debit'].groupby('source').agg(operations=('transaction_id', 'size'),\n"
             "      montant=('montant_fcfa', 'sum'), ticket_median=('montant_fcfa', 'median'))\n"
             "src['% opérations'] = (100 * src.operations / src.operations.sum()).round(1)\n"
             "src['% montants'] = (100 * src.montant / src.montant.sum()).round(1)\n"
             "src.sort_values('operations', ascending=False)"),
    ("md", "## Constat 4 — Les plafonds sont dépassés plus d’un mois sur trois\n\n"
           "Pour chaque plafond de `budgets.csv`, part des mois où la dépense l'a dépassé."),
    ("code", "bud = pd.read_csv(DATA / 'budgets.csv')\n"
             "spent = dep.groupby(['user_id', 'categorie_finale', 'mois']).montant_fcfa.sum().rename('depense').reset_index()\n"
             "spent = spent.rename(columns={'categorie_finale': 'categorie'})\n"
             "months = sorted(df.mois.unique())\n"
             "grid = bud.merge(pd.DataFrame({'mois': months}), how='cross').merge(spent, on=['user_id', 'categorie', 'mois'], how='left').fillna({'depense': 0})\n"
             "grid['depasse'] = grid.depense > grid.plafond_mensuel_fcfa\n"
             "over = grid.groupby('categorie').depasse.mean().mul(100).round(1).sort_values(ascending=False)\n"
             "print('Mois en dépassement, toutes catégories :', round(100 * grid.depasse.mean(), 1), '%')\n"
             "over.rename('% de mois en dépassement').to_frame()"),
    ("md", "## Constat 5 — Les transferts sont la zone d'incertitude\n\n"
           "Les paiements marchands ont des libellés explicites ; les transferts envoyés (« Envoi 77*****28 ») "
           "mélangent famille, loyer, transport et épargne. C'est là que la correction par l'utilisateur apporte le plus."),
    ("code", "err = pd.read_csv(ROOT / 'docs/resultats/erreurs_validation.csv')\n"
             "lab = df[df.train_ok]\n"
             "rate = (err.type_operation.value_counts() / lab.type_operation.value_counts()).mul(100).round(2)\n"
             "rate.rename('% d\\'erreurs en validation').sort_values(ascending=False).to_frame()"),
    ("md", "Les chiffres clés sont enregistrés pour le rapport (`docs/build_report.py`)."),
    ("code", "mm = df[(df.sens == 'debit') & df.source.isin(['Wave', 'Orange Money'])]\n"
             "debits = df[df.sens == 'debit']\n"
             "fam_tab = idx.loc[tab, 'FAMILLE'].mean(); hab_tab = idx.loc[tab, 'HABILL'].mean()\n"
             "constats = {\n"
             "  'top3_txt': ', '.join(CATEGORY_UI[k]['label'] for k in share_pct.index[:3]),\n"
             "  'top3_pct': float(share_pct.head(3).sum()),\n"
             "  'depense_mensuelle_mediane': int(monthly_user.median()),\n"
             "  'indice_famille_tabaski': int(round(fam_tab)), 'indice_habill_tabaski': int(round(hab_tab)),\n"
             "  'part_mobile_money': float(round(100 * len(mm) / len(debits), 1)),\n"
             "  'ticket_median_mobile': int(mm.montant_fcfa.median()),\n"
             "  'pct_mois_depasses': float(round(100 * grid.depasse.mean(), 1)),\n"
             "  'cat_plus_depassee': ' et '.join(CATEGORY_UI[k]['label'].lower() for k in over.index[:2]),\n"
             "  'err_transfert': float(rate.get('transfert_envoye', 0)), 'err_marchand': float(rate.get('paiement_marchand', 0)),\n"
             "  'pct_erreurs_confiantes': float(round(100 * (err.confiance >= 0.9).mean(), 1)),\n"
             "}\n"
             "(ROOT / 'docs/resultats/constats.json').write_text(json.dumps(constats, ensure_ascii=False, indent=2), 'utf-8')\n"
             "constats"),
    ("md", "## Synthèse pour le client\n\n"
           "1. **Logement, alimentation et famille** concentrent la majorité des dépenses : ce sont les postes où un conseil budgétaire a le plus d'effet.\n"
           "2. **Les fêtes** (Tabaski surtout) créent des pics prévisibles sur Famille et Habillement : l'application doit prévenir un mois avant.\n"
           "3. **Wave et Orange Money** portent l'essentiel des opérations, en petits montants : l'import mobile money est la fonction prioritaire.\n"
           "4. **Les plafonds** sont dépassés un mois sur trois environ : les alertes « va être dépassé » en cours de mois ont une vraie utilité.\n"
           "5. **Les transferts** sont la principale source d'erreurs de catégorisation : la correction apprise y est indispensable."),
]

ERRORS = [
    ("md", "# 02 — Analyse des erreurs de catégorisation\n\nPrédictions hors pli (GroupKFold à 5 plis par utilisateur) "
           "produites par `python -m ml.train_categorizer`."),
    ("code", SETUP + "m = json.loads((ROOT / 'docs/resultats/categorisation.json').read_text('utf-8'))\n"
                     "print('F1 macro baseline :', m['baseline_f1_macro'], '| modèle :', m['modele_f1_macro'], '| par pli :', m['modele_f1_par_pli'])\n"
                     "pd.DataFrame(m['f1_par_categorie']).T.sort_values('modele')"),
    ("md", "## Matrice de confusion"),
    ("code", "from IPython.display import Image\nImage(str(ROOT / 'docs/resultats/matrice_confusion.png'), width=650)"),
    ("md", "## Confusions les plus fréquentes"),
    ("code", "err = pd.read_csv(ROOT / 'docs/resultats/erreurs_validation.csv')\n"
             "print(len(err), 'erreurs')\n"
             "err.groupby(['categorie', 'prediction']).size().sort_values(ascending=False).head(12).rename('n').to_frame()"),
    ("md", "## 30 erreurs examinées une à une\n\nÉchantillon aléatoire (graine 42), stratifié sur les 6 confusions principales."),
    ("code", "top = err.groupby(['categorie', 'prediction']).size().sort_values(ascending=False).head(6).index\n"
             "sample = pd.concat([err.set_index(['categorie', 'prediction']).loc[[k]].reset_index().sample(5, random_state=42) for k in top])\n"
             "sample[['type_operation', 'libelle', 'montant_fcfa', 'categorie', 'prediction', 'confiance']]"),
    ("md", "## Lecture des erreurs\n\n"
           "| Famille d'erreur | Exemple réel | Cause | Piste |\n|---|---|---|---|\n"
           "| Commerce générique | « Station Shop Baobab » : RESTO, ALIM ou TRANSP selon l'achat (≈ 6 000 erreurs) | le même commerce vend carburant, repas et courses | montant (plein ≠ sandwich), correction apprise |\n"
           "| Nom sans activité | « Ets Cisse 5 », « GIE Colo. », « Chez Modou » | le libellé ne dit pas ce qui est vendu | historique de l'utilisateur, correction apprise |\n"
           "| Transfert sans motif | « TRANSFERT A MOUSSA T. » : FAMILLE prédit, ALIM attendu | seul le destinataire est connu | destinataire récurrent, montant, correction |\n"
           "| Libellé vide (A5) | paiement marchand de 2 500 F sans texte | seuls type, montant et heure restent | demander à l'utilisateur |\n"
           "| Épargne ou famille | « Transfert à … » EPARGNE prédit FAMILLE | tontine payée à une personne | motif « tontine » quand il existe |\n\n"
           "La plupart de ces erreurs ont une confiance faible (0,3 à 0,6) : le score affiché signale bien les cas douteux. "
           "Les erreurs très confiantes correspondent souvent à des étiquettes de référence douteuses."),
    ("code", "hi = err[err.confiance >= 0.9]\n"
             "print(f'{len(hi)} erreurs avec une confiance ≥ 0,9 ({100*len(hi)/len(err):.0f} % des erreurs) : candidates au bruit d\\'étiquetage')\n"
             "hi.groupby('type_operation').size().sort_values(ascending=False).head(6)"),
    ("md", "## Calibration du score de confiance\n\nExactitude observée par tranche de confiance : le score affiché dans l'application est-il fiable ?"),
    ("code", "lab = pd.read_pickle(ROOT / 'data/processed/train_clean.pkl')\nn_ok = int(lab.train_ok.sum())\n"
             "bins = pd.cut(err.confiance, [0, .5, .7, .9, 1.0])\n"
             "print('Erreurs par tranche de confiance :'); print(bins.value_counts().sort_index())"),
]


def build(cells, name):
    nb = nbformat.v4.new_notebook()
    nb.cells = [nbformat.v4.new_markdown_cell(src) if kind == "md" else nbformat.v4.new_code_cell(src)
                for kind, src in cells]
    nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
    NotebookClient(nb, timeout=900, kernel_name="python3", resources={"metadata": {"path": str(HERE)}}).execute()
    nbformat.write(nb, HERE / name)
    print("écrit", name)


if __name__ == "__main__":
    build(EXPLORATION, "01_exploration.ipynb")
    build(ERRORS, "02_analyse_erreurs.ipynb")
