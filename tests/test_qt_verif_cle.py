"""Phase 2E étape 3b — Tester la clé API (pur, hors Qt) avec un faux client, sans réseau réel.

Trois cas : valide / refusée / pas de réseau (+ clé vide). L'appel est minimal et ne consomme pas
de jetons (client.models.list()). La clé n'apparaît jamais dans le message rendu ni dans un
journal. Faux client injecté par fabrique_client. Données fabriquées.
"""
import logging

import anthropic
import httpx

from trios_qt import verif_cle


def _req():
    return httpx.Request("GET", "https://api.anthropic.com/v1/models")


def _fabrique_ok(cle):
    class C:
        def __init__(self):
            self.models = self

        def list(self):
            return ["claude-sonnet-5-5"]
    return C()


def _fabrique_refus(cle):
    class C:
        def __init__(self):
            self.models = self

        def list(self):
            raise anthropic.AuthenticationError(
                message="invalid x-api-key", response=httpx.Response(401, request=_req()),
                body=None)
    return C()


def _fabrique_reseau(cle):
    class C:
        def __init__(self):
            self.models = self

        def list(self):
            raise anthropic.APIConnectionError(message="connexion", request=_req())
    return C()


class TestTesterCle:

    def test_cle_valide(self):
        statut, _ = verif_cle.tester_cle("sk-ant-bonne", fabrique_client=_fabrique_ok)
        assert statut == verif_cle.VALIDE

    def test_cle_refusee(self):
        statut, _ = verif_cle.tester_cle("sk-mauvaise", fabrique_client=_fabrique_refus)
        assert statut == verif_cle.REFUSEE

    def test_pas_de_reseau(self):
        statut, _ = verif_cle.tester_cle("sk-ant-bonne", fabrique_client=_fabrique_reseau)
        assert statut == verif_cle.RESEAU

    def test_cle_vide(self):
        statut, _ = verif_cle.tester_cle("   ", fabrique_client=_fabrique_ok)
        assert statut == verif_cle.VIDE


class TestCleJamaisDivulguee:

    def test_cle_absente_des_messages_et_journaux(self, caplog):
        cle = "sk-ant-SECRET-abcdef123456"
        with caplog.at_level(logging.DEBUG):
            for fab in (_fabrique_ok, _fabrique_refus, _fabrique_reseau):
                _, message = verif_cle.tester_cle(cle, fabrique_client=fab)
                assert cle not in message
        assert cle not in caplog.text
