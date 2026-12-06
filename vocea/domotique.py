"""Lien avec Nestor, le service local qui pilote les prises et les ampoules (projet séparé).

Nestor écoute sur http://127.0.0.1:8765 (réglage `domotique: adresse`). Vocea lui envoie la
phrase d'une commande « domotique » et montre sa réponse dans la vignette. Si Nestor ne tourne
pas, rien ne change pour la dictée : les commandes domotiques répondent « Nestor ne répond pas ».

Bibliothèque standard seulement (urllib) : pas de dépendance en plus.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

log = logging.getLogger(__name__)

ADRESSE_DEFAUT = "http://127.0.0.1:8765"
# Listes de Nestor utilisables dans les commandes variables (<appareil>, <ampoule>…)
LISTES_NESTOR = ("appareils", "ampoules", "imprimantes", "couleurs")


class NestorAbsent(Exception):
    """Nestor ne répond pas (pas lancé, ou adresse fausse)."""


class Client:
    def __init__(self, adresse: str = ADRESSE_DEFAUT, delai_s: float = 8.0) -> None:
        self.adresse = adresse.rstrip("/")
        self.delai_s = delai_s

    def _appel(self, methode: str, chemin: str, corps: dict | None = None,
               delai: float | None = None) -> dict:
        donnees = json.dumps(corps).encode("utf-8") if corps is not None else None
        req = urllib.request.Request(self.adresse + chemin, data=donnees, method=methode)
        req.add_header("Content-Type", "application/json")
        req.add_header("X-Nestor", "1")        # exigé par Nestor pour tout ordre
        try:
            with urllib.request.urlopen(req, timeout=delai or self.delai_s) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                return json.loads(e.read().decode("utf-8"))
            except Exception:
                raise NestorAbsent(f"réponse HTTP {e.code}") from e
        except (urllib.error.URLError, OSError, ValueError) as e:
            raise NestorAbsent(str(e)) from e

    def envoyer(self, texte: str, confirme: bool = False) -> dict:
        """Exécute une phrase : {"ok", "reponse", "confirmation"?}."""
        return self._appel("POST", "/phrase", {"texte": texte, "confirme": confirme})

    def repondre(self, texte: str) -> dict:
        """Réponse à la question que Nestor vient de poser (« Comment l'appeler ? »)."""
        return self._appel("POST", "/reponse", {"texte": texte})

    def comprendre(self, texte: str) -> bool:
        """Nestor comprend-elle la phrase ? (rien n'est exécuté)"""
        return bool(self._appel("POST", "/comprendre", {"texte": texte}, delai=1.0).get("compris"))

    def listes(self) -> dict[str, list[str]]:
        """{appareil: […], ampoule: […], imprimante: […], couleur: […]} (noms au singulier,
        comme dans les commandes : <appareil>)."""
        r = self._appel("GET", "/listes", delai=1.0)
        return {nom[:-1]: [str(x) for x in r.get(nom) or []] for nom in LISTES_NESTOR}


def depuis_reglages(section: dict) -> Client | None:
    if not section.get("actif", True):
        return None
    return Client(str(section.get("adresse") or ADRESSE_DEFAUT),
                  float(section.get("delai_s", 8)))
