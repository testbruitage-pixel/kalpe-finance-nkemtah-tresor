| Code | Anomalie | Nombre | Décision | Justification |
|---|---|---:|---|---|
| A1 | Lignes en double (identifiant et contenu identiques) | 4 193 | exclure | Une même opération comptée deux fois fausserait l'entraînement et doublerait les dépenses. |
| A2 | Dates au format JJ/MM/AAAA HH:MM au lieu de l'ISO | 12 579 | corriger | La date reste lisible sans ambiguïté (jour en premier) ; seules les secondes manquent. |
| A3 | Source mal orthographiée ('WAVE ', 'OM', 'banque', 'especes') | 16 772 | corriger | Même canal sous une autre graphie : on ramène aux 4 valeurs du README. |
| A4 | Montant négatif (le sens est déjà donné par la colonne sens) | 1 677 | corriger | Toutes ces lignes sont des débits : on garde la valeur absolue. |
| A5 | Libellé vide | 2 096 | conserver | Le type d'opération, le montant et la source suffisent souvent ; le modèle doit savoir traiter ce cas, qui peut arriver à l'import. |
| A6 | Catégorie manquante | 8 386 | exclure (entraînement) | Sans étiquette, la ligne ne sert pas à l'apprentissage ; elle reste dans l'historique de prévision avec la catégorie prédite par le modèle. |
| A7 | Crédit (argent reçu) étiqueté comme une dépense | 358 | corriger | Toutes les opérations reçues du jeu sont des revenus (salaire, paiement client, dépôt) : on les réétiquette REVENU. |
| A8 | Étiquette incohérente avec le type (ex. achat de crédit classé SANTE) | 1 367 | exclure (entraînement) | Bruit d'étiquetage réparti uniformément entre les catégories : appris tel quel, il dégrade le modèle. Ces lignes gardent la catégorie prédite pour la prévision. |
| A9 | Montant aberrant : plus de 20 fois la médiane du couple (type, catégorie) et multiple de 100 | 491 | corriger (÷100) | Ex. facture SEN'EAU de 740 000 F pour une médiane de 6 600 F : un facteur 100 (deux zéros de trop) explique la quasi-totalité des cas. Le montant d'origine est conservé dans montant_brut. |
| A10 | Code catégorie hors des 15 codes de categories.csv | 0 | exclure | Aucun cas trouvé : le contrôle reste dans le pipeline. |

Lignes brutes : 423 495 — après dédoublonnage : 419 302 — utilisables pour l'entraînement : 409 549
