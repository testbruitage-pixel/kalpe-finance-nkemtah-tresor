"""Libellés, couleurs et icônes des catégories, et format des montants pour les gabarits."""

CATEGORY_UI = {
    "ALIM":    {"label": "Alimentation",           "color": "#2f9e6b", "icon": "🛒"},
    "RESTO":   {"label": "Restauration",           "color": "#e07a3f", "icon": "🍽️"},
    "TRANSP":  {"label": "Transport",              "color": "#3a7bd5", "icon": "🚕"},
    "LOGEM":   {"label": "Logement",               "color": "#7c5cc4", "icon": "🏠"},
    "FACTURE": {"label": "Eau et électricité",     "color": "#d4a72c", "icon": "💡"},
    "TELECOM": {"label": "Téléphone et internet",  "color": "#1fa3b8", "icon": "📶"},
    "SANTE":   {"label": "Santé",                  "color": "#d9486a", "icon": "⚕️"},
    "EDUC":    {"label": "Éducation et formation", "color": "#5466c9", "icon": "🎓"},
    "LOISIR":  {"label": "Loisirs et abonnements", "color": "#b5559e", "icon": "🎬"},
    "HABILL":  {"label": "Habillement et beauté",  "color": "#c7703a", "icon": "👗"},
    "FAMILLE": {"label": "Famille et cérémonies",  "color": "#a1673c", "icon": "👪"},
    "FRAIS":   {"label": "Frais financiers",       "color": "#6f7a86", "icon": "🏦"},
    "EPARGNE": {"label": "Épargne et tontine",     "color": "#2e8b8b", "icon": "🐷"},
    "RETRAIT": {"label": "Retrait d'espèces",      "color": "#8a8f98", "icon": "💵"},
    "REVENU":  {"label": "Revenus",                "color": "#1f8a4c", "icon": "💰"},
}


def fcfa(value) -> str:
    """12500 -> « 12 500 F »"""
    if value is None:
        return "—"
    return f"{int(round(float(value))):,}".replace(",", " ") + " F"
