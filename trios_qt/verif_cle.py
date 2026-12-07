"""Test de la clé API Anthropic (pur, hors Qt), lancé par l'écran Réglages dans un fil.

Un appel minimal qui ne consomme pas de jetons (client.models.list()). Rend (statut, message) ;
la clé n'est jamais mise dans le message ni journalisée. Un faux client s'injecte par
fabrique_client pour les tests (aucun réseau).
"""
VALIDE = "valide"
REFUSEE = "refusee"
RESEAU = "reseau"
VIDE = "vide"


def tester_cle(cle, fabrique_client=None):
    """(statut, message) après un appel minimal (liste des modèles, 0 jeton). Ne lève jamais."""
    cle = (cle or "").strip()
    if not cle:
        return VIDE, "Aucune clé saisie."
    fabrique = fabrique_client or _client_reel
    try:
        client = fabrique(cle)
        client.models.list()   # appel minimal : vérifie la clé sans consommer de jetons
    except Exception as exc:   # jamais propagé à l'écran ; message sans la clé
        return _classer(exc)
    return VALIDE, "Clé valide."


def _client_reel(cle):
    import anthropic
    return anthropic.Anthropic(api_key=cle, max_retries=0)


def _classer(exc):
    import anthropic
    if isinstance(exc, anthropic.AuthenticationError):
        return REFUSEE, "Clé refusée par l'API."
    if isinstance(exc, anthropic.APIConnectionError):
        return RESEAU, "Pas de réseau ou API injoignable."
    # Autre erreur (quota, 5xx…) : on reste prudent et on ne divulgue jamais la clé.
    return RESEAU, "Vérification impossible pour le moment."
