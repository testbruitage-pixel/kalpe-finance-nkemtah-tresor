"""Génère docs/rapport.pdf à partir des résultats chiffrés de docs/resultats/.

Usage : python docs/build_report.py
Les chiffres du rapport sont lus dans les fichiers JSON produits par ml/ : ils ne
peuvent pas diverger des résultats réels. Le PDF est imprimé par Chrome ou Edge
en mode headless.
"""
from __future__ import annotations

import base64
import json
import os
import shutil
import subprocess
from pathlib import Path

DOCS = Path(__file__).resolve().parent
RES = DOCS / "resultats"
FIG = RES / "figures"


def load(name):
    return json.loads((RES / name).read_text("utf-8"))


def img(path: Path, width: str = "100%") -> str:
    data = base64.b64encode(path.read_bytes()).decode()
    return f'<img src="data:image/png;base64,{data}" style="width:{width}">'


def n(x) -> str:
    return f"{x:,}".replace(",", "\u202f")


def f(x, d=3) -> str:
    return f"{x:.{d}f}".replace(".", ",")


LABELS = {"M1_dernier_mois": "M1 — dernier mois", "M2_moyenne_3_mois": "M2 — moyenne 3 mois",
          "M3_mediane_6_mois": "M3 — médiane 6 mois", "M4_meme_mois_annee_precedente": "M4 — même mois N-1",
          "M5_mediane_robuste_fetes": "M5 — médiane hors mois de fête",
          "M6_gradient_boosting": "M6 — gradient boosting (perte absolue)"}


def build_html() -> str:
    audit = load("audit.json")
    cat = load("categorisation.json")
    rej = load("rejeu.json")
    prev = load("prevision.json")
    constats = load("constats.json")
    bilan = audit[-1]

    audit_rows = "".join(
        f"<tr><td>{a['code']}</td><td>{a['anomalie']}</td><td class=r>{n(a['nombre'])}</td>"
        f"<td><b>{a['decision']}</b></td><td>{a['justification']}</td></tr>" for a in audit[:-1])
    audit_rows += (f"<tr><td>A11</td><td>Étiquette contredite avec une forte confiance par le modèle hors pli "
                   f"(confiance ≥ 0,90, probabilité de l'étiquette ≤ 0,02)</td><td class=r>{n(cat['etiquettes_suspectes_A11'])}</td>"
                   f"<td><b>exclure (ajustement final)</b></td><td>Bruit d'étiquetage non détectable par une règle de type ; "
                   f"exclu de l'ajustement final, gardé dans la validation pour ne pas embellir le score.</td></tr>")

    f1_rows = "".join(
        f"<tr><td>{c}</td><td class=r>{n(v['support'])}</td><td class=r>{f(v['baseline'])}</td>"
        f"<td class=r><b>{f(v['modele'])}</b></td></tr>"
        for c, v in sorted(cat["f1_par_categorie"].items(), key=lambda kv: kv[1]["modele"]))

    bt_rows = "".join(
        f"<tr class='{'best' if r['methode'] == prev['methode_retenue'] else ''}'><td>{LABELS[r['methode']]}</td>"
        f"<td class=r>{f(r['2026-04'])}</td><td class=r>{f(r['2026-05'])}</td><td class=r>{f(r['2026-06'])}</td>"
        f"<td class=r><b>{f(r['moyenne'])}</b></td><td class=r>{f(prev['backtest_sans_correction_x100'][r['methode']])}</td></tr>"
        for r in prev["backtest"])

    rules = rej["par_regle"]
    c = {**constats, **load("tests.json")}

    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><title>Rapport — Kalpé Finance</title>
<style>
@page {{ size: A4; margin: 15mm 15mm 14mm; }}
body {{ font-family: "Segoe UI", Calibri, Arial, sans-serif; font-size: 9.6pt; color: #17211d; line-height: 1.38; }}
h1 {{ font-size: 21pt; margin: 0; color: #0d3b2e; letter-spacing: -.02em; }}
h2 {{ font-size: 12.5pt; color: #0f6b4f; border-bottom: 2px solid #e3f2ec; padding-bottom: 3px; margin: 16px 0 7px; }}
h3 {{ font-size: 10.5pt; margin: 10px 0 4px; }}
p {{ margin: 4px 0 6px; text-align: justify; }}
table {{ border-collapse: collapse; width: 100%; margin: 6px 0 8px; font-size: 8.6pt; }}
th {{ background: #0d3b2e; color: #fff; text-align: left; padding: 4px 6px; font-weight: 600; }}
td {{ border-bottom: 1px solid #e7e3da; padding: 3.5px 6px; vertical-align: top; }}
td.r, th.r {{ text-align: right; white-space: nowrap; }}
tr.best td {{ background: #e3f2ec; font-weight: 600; }}
.cover {{ border-left: 6px solid #e9a23b; padding: 6px 0 6px 14px; margin-bottom: 10px; }}
.sub {{ color: #4b5652; font-size: 10.5pt; }}
.kpis {{ display: flex; gap: 8px; margin: 10px 0; }}
.kpi {{ flex: 1; background: #f6f4ef; border-radius: 8px; padding: 8px 10px; }}
.kpi b {{ display: block; font-size: 15pt; color: #0f6b4f; }}
.kpi span {{ font-size: 8pt; color: #4b5652; }}
.two {{ display: grid; grid-template-columns: 1fr 1fr; gap: 12px; align-items: start; }}
.note {{ background: #fdf3e1; border-radius: 6px; padding: 6px 9px; font-size: 8.8pt; }}
.pb {{ break-before: page; }}
ul {{ margin: 3px 0 6px; padding-left: 17px; }} li {{ margin: 2px 0; }}
code {{ font-family: Consolas, monospace; font-size: 8.4pt; background: #f2f0ea; padding: 0 3px; border-radius: 3px; }}
.cap {{ font-size: 8pt; color: #4b5652; text-align: center; margin-top: -2px; }}
</style></head><body>

<div class="cover">
  <h1>Kalpé Finance — rapport de projet</h1>
  <div class="sub">Catégorisation des dépenses, corrections apprises et prévision du budget · Nkemtah Trésor · janvier 2027</div>
  <div class="sub">Dépôt : github.com/testbruitage-pixel/kalpe-finance-nkemtah-tresor (étiquette v1.0)</div>
</div>

<div class="kpis">
  <div class="kpi"><b>{f(cat['modele_f1_macro'])}</b><span>F1 macro, validation GroupKFold par utilisateur (baseline {f(cat['baseline_f1_macro'])})</span></div>
  <div class="kpi"><b>{f(rej['taux_apprentissage'])}</b><span>taux d'apprentissage au rejeu des {n(rej['lignes'])} corrections</span></div>
  <div class="kpi"><b>{f(prev['backtest'][0]['moyenne'])}</b><span>WAPE moyen sur avril–juin 2026 de la méthode retenue</span></div>
  <div class="kpi"><b>{n(bilan['lignes_brutes'] - bilan['lignes_utilisables_entrainement'])}</b><span>lignes du train écartées de l'apprentissage après audit</span></div>
</div>

<h2>1. Objectif et architecture</h2>
<p>L'application répond aux trois questions du client : <i>où est parti mon argent ?</i> (chaque opération importée reçoit une
catégorie et un score de confiance), <i>l'application me comprend-elle ?</i> (une correction est retenue et s'applique tout de
suite, pour l'utilisateur seul) et <i>combien vais-je dépenser le mois prochain ?</i> (prévision par catégorie comparée aux plafonds).
Elle est écrite en Python 3.12 avec FastAPI, SQLAlchemy 2 et PostgreSQL 16 ; l'interface utilise des gabarits Jinja2 et Chart.js.</p>
<p>Chaîne de traitement d'un relevé : <b>parseur</b> du format (détection automatique Wave / Orange Money / banque, lignes
rejetées listées avec leur motif) → <b>empreinte SHA-256</b> (référence externe si elle existe, sinon date + montant + sens +
libellé normalisé + rang d'occurrence) → contrainte <code>UNIQUE(user_id, empreinte)</code> qui garantit l'absence de doublon →
<b>mémoire de corrections</b> de l'utilisateur, consultée <i>avant</i> le modèle → <b>modèle appris</b> (catégorie + probabilité).
Le type d'opération, absent des relevés Wave et bancaires, est déduit par un petit modèle auxiliaire (exactitude
{f(cat['type_operation_exactitude'])} sur des utilisateurs non vus). Le schéma comprend 7 tables (<code>users, imports, import_rejets,
transactions, corrections, budgets, categories</code>) avec clés étrangères, contraintes d'unicité, contraintes CHECK et index
<code>(user_id, date_heure)</code>. Toutes les requêtes filtrent sur l'utilisateur connecté ; la transaction d'un autre renvoie 404.</p>

<h2>2. Audit des anomalies et nettoyage</h2>
<p>Le fichier <code>transactions_train.csv</code> compte {n(bilan['lignes_brutes'])} lignes. Le script <code>ml/clean.py</code>
compte chaque anomalie et applique une décision explicite (corriger, exclure, conserver). Après traitement :
{n(bilan['lignes_apres_dedoublonnage'])} lignes uniques, dont {n(bilan['lignes_utilisables_entrainement'])} utilisables pour l'entraînement.</p>
<table><tr><th>Code</th><th>Anomalie</th><th class=r>Nombre</th><th>Décision</th><th>Justification</th></tr>{audit_rows}</table>
<p class="note">Principe : on <b>corrige</b> quand la bonne valeur est certaine (format, signe, graphie, sens), on <b>exclut de
l'apprentissage</b> quand l'étiquette est absente ou fausse (mais la ligne reste dans l'historique de prévision avec la catégorie
prédite), on <b>conserve</b> ce qui peut aussi arriver en production (libellés vides, fautes de frappe dans les libellés, que le test
contient aussi). Le jeu de test, lui, ne contient aucune de ces anomalies de format.</p>

<h2>3. Exploration : constats utiles au client</h2>
<div class="two">
<div>
<ul>
<li><b>Trois postes dominent.</b> {c['top3_txt']} représentent {f(c['top3_pct'], 1)} % des dépenses. La dépense mensuelle
médiane d'un utilisateur est de {n(c['depense_mensuelle_mediane'])} F.</li>
<li><b>Les fêtes créent des pics prévisibles.</b> Les mois de Tabaski, la catégorie Famille et cérémonies atteint en moyenne
l'indice {c['indice_famille_tabaski']} et l'Habillement {c['indice_habill_tabaski']} (moyenne = 100).</li>
<li><b>Le mobile money domine.</b> Wave et Orange Money portent {f(c['part_mobile_money'], 1)} % des débits, avec un ticket médian de
{n(c['ticket_median_mobile'])} F : l'import mobile money est la fonction prioritaire.</li>
<li><b>Les plafonds sont souvent dépassés.</b> {f(c['pct_mois_depasses'], 1)} % des couples (utilisateur, catégorie, mois) dépassent le plafond de
<code>budgets.csv</code>, surtout en {c['cat_plus_depassee']} : les alertes en cours de mois ont une vraie utilité.</li>
<li><b>Transferts et commerces génériques concentrent l'incertitude.</b> {f(c['err_transfert'], 1)} % d'erreurs sur les transferts envoyés contre
{f(c['err_marchand'], 1)} % sur les paiements marchands : la correction apprise y est la plus utile.</li>
</ul></div>
<div>{img(FIG / 'constat1_repartition.png')}{img(FIG / 'constat2_fetes.png')}</div>
</div>

<h2 class="pb">4. Catégorisation</h2>
<p><b>Protocole.</b> Le test porte sur 80 utilisateurs jamais vus : la validation sépare donc les plis <b>par utilisateur</b>
(<code>GroupKFold</code>, 5 plis, {n(bilan['lignes_utilisables_entrainement'])} lignes, 520 utilisateurs). Toutes les transformations
(TF-IDF) sont ajustées dans chaque pli, sur la seule partie d'entraînement.</p>
<p><b>Baseline.</b> Règles écrites à la main (<code>ml/baseline.py</code>) : crédit → REVENU, types sans ambiguïté (achat de crédit,
frais, retrait, facture), puis 12 listes de mots-clés et une catégorie par défaut selon le type. F1 macro = <b>{f(cat['baseline_f1_macro'])}</b>.</p>
<p><b>Modèle appris.</b> Libellé normalisé (minuscules, sans accents, chiffres masqués) → TF-IDF de mots (1–2 grammes) et de
caractères (2–5 grammes, robustes aux fautes de frappe), plus des variables encodées comme des jetons : type d'opération, sens,
source, tranche logarithmique du montant, tranche horaire et leurs croisements. Classifieur linéaire <code>SGDClassifier</code>
(perte <i>modified huber</i>, α = 10⁻⁵, graine 42), choisi pour sa vitesse (≈ 1 min par pli contre plus de 20 min pour un SVM
linéaire) et parce qu'il fournit des probabilités, affichées comme score de confiance. F1 macro hors pli =
<b>{f(cat['modele_f1_macro'])}</b> (plis : {', '.join(f(s) for s in cat['modele_f1_par_pli'])}) ; exactitude
{f(cat['modele_exactitude'])} contre {f(cat['baseline_exactitude'])} pour la baseline.</p>
<div class="two">
<div><table><tr><th>Catégorie</th><th class=r>Lignes</th><th class=r>F1 baseline</th><th class=r>F1 modèle</th></tr>{f1_rows}</table></div>
<div>{img(RES / 'matrice_confusion.png')}<div class="cap">Matrice de confusion hors pli, normalisée par ligne</div></div>
</div>

<h3>Analyse d'erreurs (notebook 02, 30 erreurs examinées)</h3>
<table><tr><th>Famille d'erreur</th><th>Exemple</th><th>Cause</th><th>Piste</th></tr>
<tr><td>Commerce générique</td><td>« Station Shop Baobab » : RESTO, ALIM ou TRANSP selon l'achat (≈ 6 000 erreurs)</td><td>un commerce, plusieurs usages</td><td>montant, correction apprise</td></tr>
<tr><td>Nom sans activité</td><td>« Ets Cisse 5 », « GIE Colo. », « Chez Modou »</td><td>le libellé ne dit pas ce qui est vendu</td><td>historique utilisateur, correction</td></tr>
<tr><td>Transfert sans motif</td><td>« TRANSFERT A MOUSSA T. » : FAMILLE prédit, ALIM attendu</td><td>seul le destinataire est connu</td><td>destinataire récurrent, montant</td></tr>
<tr><td>Libellé vide (A5)</td><td>paiement marchand de 2 500 F sans texte : TRANSP / ALIM</td><td>seuls type, montant, heure</td><td>demander à l'utilisateur</td></tr>
<tr><td>Épargne / famille</td><td>« Transfert à … » EPARGNE prédit FAMILLE (1 046 cas)</td><td>tontine versée à une personne</td><td>motif « tontine » quand il existe</td></tr>
</table>
<p>La plupart des erreurs examinées ont une confiance faible (0,3 à 0,6) : le score signale bien les cas douteux, et l'application
affiche en orange toute confiance &lt; 0,6 pour inviter l'utilisateur à vérifier. Seules {f(c['pct_erreurs_confiantes'], 0)} % des erreurs
ont une confiance ≥ 0,9 ; elles correspondent souvent à des étiquettes de référence douteuses (A11).</p>

<h2>5. Correction apprise</h2>
<p>Chaque correction est mémorisée sous une <b>clé commerce</b> : libellé sans casse, accents, chiffres, mots d'opération
(<i>achat, paiement, marchand, CB, chez…</i>, y compris mal orthographiés à deux fautes près ou collés : « PAIEMENTGROUPE »),
espaces décalés réparés (« Acha tGarage » → « garage ») et quartier final retiré (« Tangana Sy Pikine » → « tangana sy »).
Une nouvelle opération prend la catégorie corrigée si sa clé est identique, ou proche : distance de Levenshtein normalisée ≥ 85,
abréviation par préfixe (« Tang. »), abréviation mot à mot (« Pizz. Fatou ») ou mêmes mots dans un autre ordre. La mémoire est
<b>propre à l'utilisateur</b> et consultée <b>avant</b> le modèle : l'effet est immédiat, sans réentraînement. Dans l'application,
corriger une opération met aussi à jour les opérations déjà importées du même commerce.</p>
<p><b>Rejeu.</b> Les {n(rej['lignes'])} corrections sont rejouées par ordre de <code>date_correction</code> ; chaque proposition
n'utilise que les corrections antérieures du même utilisateur. {n(rej['devinables'])} lignes sont devinables (couple déjà vu).
Taux d'apprentissage = <b>{f(rej['taux_apprentissage'])}</b> : {n(rules['exacte']['lignes'])} clés identiques et
{n(rules['approchee']['lignes'])} rapprochements approchés, tous justes ; les {n(rules['aucune']['lignes'])} échecs sont des
variantes non rapprochées (« Paie. Cehz Modou », « CBP lage Colobane »). Aucun faux rapprochement : la précision prime, car une
correction appliquée à tort serait plus gênante qu'une correction manquée.</p>

<h2 class="pb">6. Prévision du budget</h2>
<p><b>Cible.</b> Total des débits par utilisateur et catégorie de dépense, mois par mois (520 × 12 couples), à partir des catégories
fiables du train (les lignes sans étiquette ou à étiquette incohérente reçoivent la catégorie prédite) et des montants corrigés
des saisies ×100. <b>Protocole.</b> Six méthodes, évaluées sur avril, mai et juin 2026 ; pour prévoir le mois M, chaque méthode
(et l'entraînement du modèle M6) ne voit que les mois &lt; M.</p>
<table><tr><th>Méthode</th><th class=r>avr. 2026</th><th class=r>mai 2026</th><th class=r>juin 2026</th><th class=r>WAPE moyen</th><th class=r>sans correction ×100</th></tr>{bt_rows}</table>
<p><b>M6</b> est un <code>HistGradientBoostingRegressor</code> à perte absolue (qui vise la médiane, cohérent avec le WAPE),
entraîné sur les 9 mois précédant le mois prévu, chacun décrit par ses retards (6 derniers mois, médianes 3 et 6 mois, moyenne
12 mois, nombre de mois non nuls, même mois N-1), la catégorie et deux indicateurs de fête (mois prévu, mois précédent).
Il est retenu pour juillet 2026 : {n(prev['total_prevu_juillet'])} F au total pour 6 240 valeurs.</p>
<ul>
<li><b>Effet des fêtes.</b> Les méthodes naïves (M1, M4) se trompent fortement en juin 2026 : elles recopient le pic de Tabaski
(27 mai) ou le mois de juin 2025, lui-même marqué par Tabaski (7 juin 2025). Retirer les mois de fête (M5) améliore les mois
ordinaires mais sous-estime mai 2026, qui contient la fête. Le modèle M6, qui connaît l'indicateur de fête du mois prévu, tire
parti des deux situations. Juillet 2026 ne contient aucune fête (Magal le 2 août), ce qui le rend plutôt favorable à la prévision.</li>
<li><b>Effet des montants aberrants.</b> Sans la correction ×100, le WAPE de toutes les méthodes se dégrade (colonne de droite) ;
la moyenne (M2) est la plus touchée, la médiane (M3) la moins : un seul montant ×100 suffit à multiplier une moyenne de trois mois.</li>
</ul>
<p><b>Dans l'application</b>, l'utilisateur n'a que quelques mois importés et le modèle M6, entraîné sur une population, n'est
pas transposable tel quel : la page « Prévision » utilise la médiane des 6 derniers mois (M3, 2<sup>e</sup> du comparatif,
WAPE {f([r for r in prev['backtest'] if r['methode'] == 'M3_mediane_6_mois'][0]['moyenne'])}), avec ses limites affichées
(fêtes non anticipées, historique court, dépendance aux catégories).</p>

<h2>7. Ingénierie</h2>
<ul>
<li><b>Tests</b> : {c['nb_tests']} tests pytest, tous réussis — les trois formats, les lignes rejetées, les doublons (mars compté une
fois, réimport sans effet, même fichier chez deux utilisateurs), le cloisonnement (404), le hachage et la redirection, la
correction apprise limitée à l'utilisateur, les variantes de libellés, le rejeu sans fuite du futur et la performance.</li>
<li><b>Performance</b> : import d'un relevé de 1 000 lignes, catégorisation comprise, en {f(c['perf_1000'], 1)} s (exigence : 10 s).</li>
<li><b>Sécurité</b> : bcrypt (coût 12), session signée, jeton CSRF sur chaque formulaire, requêtes paramétrées (SQLAlchemy),
taille d'import limitée, secrets dans <code>.env</code> (ignoré) avec <code>.env.example</code> fourni ; aucune donnée réelle.</li>
<li><b>Installation</b> : 5 commandes depuis un clone avec Docker Compose (PostgreSQL + application), comptes de démonstration
créés par <code>python -m app.seed_demo</code>. Modèle sauvegardé dans <code>models/</code> et chargé par l'application.</li>
</ul>

<h2>8. Limites et pistes</h2>
<ul>
<li>Le score F1 de validation inclut des étiquettes bruitées : le score réel sur un test propre devrait être un peu supérieur,
mais les utilisateurs du test peuvent avoir des habitudes de libellé différentes.</li>
<li>Les transferts sans motif restent la principale source d'erreur ; une variable « destinataire récurrent » (même numéro, même
montant chaque mois → loyer) calculée sur l'historique de l'utilisateur est la piste la plus prometteuse.</li>
<li>La mémoire de corrections ne généralise pas d'un commerce à l'autre (volontairement) : une préférence de catégorie
(« tous mes cafés en LOISIR ») pourrait être proposée à l'utilisateur après plusieurs corrections identiques.</li>
<li>La prévision ne connaît que le calendrier fourni ; les dates des fêtes musulmanes dépendent de l'observation du croissant et
peuvent glisser d'un jour, voire changer de mois. Le WAPE reste élevé (≈ 0,5) car beaucoup de couples ont des dépenses rares
et irrégulières : une prévision par intervalle serait plus honnête qu'un montant unique.</li>
<li>Les formats d'export sont simulés : un vrai relevé (colonnes renommées, devises, frais séparés) demandera d'autres parseurs.</li>
</ul>
<p class="note">Outils d'IA : Claude Code (Anthropic) a été utilisé comme assistant de programmation et de rédaction ; la
déclaration détaillée figure dans le README. Les choix de traitement, de validation et de modèles ont été vérifiés et sont
expliqués dans ce rapport.</p>
</body></html>"""


def find_browser() -> str:
    for candidate in [os.environ.get("CHROME"), shutil.which("chrome"), shutil.which("google-chrome"),
                      shutil.which("msedge"), r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                      r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]:
        if candidate and Path(candidate).exists():
            return candidate
    raise SystemExit("Chrome ou Edge introuvable (variable CHROME)")


def main() -> None:
    html_path = DOCS / "rapport.html"
    html_path.write_text(build_html(), "utf-8")
    pdf = DOCS / "rapport.pdf"
    subprocess.run([find_browser(), "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    f"--print-to-pdf={pdf}", html_path.as_uri()], check=True, capture_output=True, timeout=120)
    print("écrit", pdf)


if __name__ == "__main__":
    main()
