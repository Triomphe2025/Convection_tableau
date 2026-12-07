"""Phase 2E étape 3b (ajout 6) — « Ouvrir l'interface classique » : lance l'exe classique trouvé
à côté, sinon message clair, jamais de plantage. Lanceur et avertisseur injectés. Pur."""
from pathlib import Path

from trios_qt import interface_classique as ic


class TestOuvrir:

    def test_trouve_lance_l_exe(self, tmp_path):
        exe = tmp_path / ic.NOM_EXE
        exe.write_bytes(b"MZ")
        lances = []
        ok, _ = ic.ouvrir(lanceur=lances.append, chemin_fn=lambda: exe)
        assert ok is True
        assert lances == [exe]

    def test_introuvable_message_sans_plantage(self):
        avertis = []
        ok, message = ic.ouvrir(lanceur=lambda _c: None, prevenir=avertis.append,
                                 chemin_fn=lambda: None)
        assert ok is False
        assert ic.NOM_EXE in message          # explique quoi mettre
        assert avertis and ic.NOM_EXE in avertis[0]

    def test_echec_de_lancement_message_sans_plantage(self, tmp_path):
        exe = tmp_path / ic.NOM_EXE
        exe.write_bytes(b"MZ")

        def _lanceur_qui_leve(_c):
            raise OSError("refusé")

        avertis = []
        ok, message = ic.ouvrir(lanceur=_lanceur_qui_leve, prevenir=avertis.append,
                                 chemin_fn=lambda: exe)
        assert ok is False                     # ne lève pas
        assert ic.NOM_EXE in message
        assert avertis
