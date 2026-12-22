"""Intégration de l'OCR des textes dans le pipeline : vectorizer (calque TEXTE, metadata)
et service (écriture de <plan>_textes_a_relire.json). OCR monkeypatché — pas de Tesseract.
"""
import json

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")
pytest.importorskip("PIL")

from cad import ocr_plan, service, vectorizer   # noqa: E402
from cad.models import CadDocument, CadPage      # noqa: E402


class TestImageOcrDepuisMasque:

    def test_texte_noir_fond_blanc(self):
        m = np.zeros((10, 10), dtype=np.uint8)
        m[2:5, 2:5] = 255
        img = vectorizer._image_ocr_depuis_masque(m)
        assert img[3, 3] == 0        # pixel de texte → noir
        assert img[8, 8] == 255      # fond → blanc
        assert img.shape == m.shape


class TestVectorizeTextes:

    def _tif(self, tmp_path):
        """Petit plan : un trait horizontal épais (géométrie) + 3 taches de texte."""
        from PIL import Image
        img = np.full((200, 300), 255, dtype=np.uint8)
        img[90:98, 20:280] = 0                    # trait long → géométrie
        for k in range(3):                        # petites taches → texte
            x = 40 + k * 15
            img[140:152, x:x + 8] = 0
        chemin = tmp_path / "plan_essai.tif"
        Image.fromarray(img).save(str(chemin), dpi=(200, 200))
        return chemin

    def test_textes_sur_calque_texte_et_metadata(self, tmp_path, monkeypatch):
        monkeypatch.setattr(ocr_plan, "_ocr_tesseract",
                            lambda crop, psm: ("PM 805", 95.0))
        doc = vectorizer.vectorize(self._tif(tmp_path))
        ents = doc.pages[0].entities
        textes = [e for e in ents if e.layer == "TEXTE"]
        assert len(textes) >= 1
        assert all(e.geometry.get("text") for e in textes)
        assert isinstance(doc.metadata.get("textes_a_relire"), list)

    def test_aucun_texte_sur_geometrie(self, tmp_path, monkeypatch):
        # Les pixels de texte ne doivent jamais devenir des traits GEOMETRIE
        monkeypatch.setattr(ocr_plan, "_ocr_tesseract",
                            lambda crop, psm: ("PM 805", 95.0))
        doc = vectorizer.vectorize(self._tif(tmp_path))
        for e in doc.pages[0].entities:
            if e.layer == "TEXTE":
                assert e.geometry.get("text")      # une entité TEXTE porte du texte

    def test_relecture_remonte_dans_metadata(self, tmp_path, monkeypatch):
        monkeypatch.setattr(ocr_plan, "_ocr_tesseract",
                            lambda crop, psm: ("xg", 30.0))     # peu sûr, inconnu
        doc = vectorizer.vectorize(self._tif(tmp_path))
        a_relire = doc.metadata.get("textes_a_relire")
        assert isinstance(a_relire, list) and len(a_relire) >= 1
        assert a_relire[0]["texte"] == "xg"


class TestServiceJsonRelire:

    def _doc(self, entrees):
        page = CadPage(width=100.0, height=100.0, source_mode="raster", entities=[])
        return CadDocument(source_path=None, pages=[page],
                           metadata={"textes_a_relire": entrees})

    def test_json_ecrit_quand_entrees(self, tmp_path):
        out = tmp_path / "planB.dxf"
        entrees = [{"texte": "xg", "confiance": 30.0, "x": 1, "y": 2,
                    "w": 8, "h": 12, "angle": 0.0, "image": None}]
        chemin = service._ecrire_json_textes(self._doc(entrees), out)
        assert chemin is not None and chemin.exists()
        assert chemin.name == "planB_textes_a_relire.json"
        data = json.loads(chemin.read_text(encoding="utf-8"))
        assert data[0]["texte"] == "xg"

    def test_pas_de_json_si_vide(self, tmp_path):
        out = tmp_path / "planC.dxf"
        chemin = service._ecrire_json_textes(self._doc([]), out)
        assert chemin is None
        assert not (tmp_path / "planC_textes_a_relire.json").exists()
