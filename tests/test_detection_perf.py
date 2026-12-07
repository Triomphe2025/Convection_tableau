"""Étape 1 (phase 2E) — optimisation de la détection sur scan : en-tête + pied lus en UNE image.

Le temps de `detecter_type` sur un scan est dominé par le nombre de lancements du process
Tesseract. La bande d'en-tête (phase 1, pour distinguer le modèle) l'avait doublé (3 → 6). En
empilant en-tête et pied en une seule image par page, on revient à un lancement par page sans
perdre la lecture de l'en-tête (le test réel `test_scan_pe102_colonnes_lues_par_tesseract` le
garantit). Données fabriquées, aucun fichier client.
"""
import io
import tempfile
from pathlib import Path
from unittest.mock import patch

import fitz
from PIL import Image

import types_documents as td
from config import Config


def _pdf_scan(n_pages, largeur_pt=595, hauteur_pt=842):
    tampon = io.BytesIO()
    Image.new('RGB', (16, 16), 'white').save(tampon, format='PNG')
    png = tampon.getvalue()
    doc = fitz.open()
    for _ in range(n_pages):
        page = doc.new_page(width=largeur_pt, height=hauteur_pt)
        page.insert_image(page.rect, stream=png)
    f = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    f.close()
    doc.save(f.name)
    doc.close()
    return Path(f.name)


class TestEmpilerBandes:

    def test_empile_chaque_bande_dans_une_image(self):
        haut = Image.new("RGB", (40, 20), (255, 0, 0))   # en-tête rouge
        bas = Image.new("RGB", (40, 30), (0, 0, 255))    # pied bleu
        combo = td._empiler_bandes([haut, bas])
        assert combo.width == 40
        assert combo.height == 20 + 30 + Config.DETECTION_BANDES_ECART_PX
        assert combo.getpixel((5, 5)) == (255, 0, 0)                 # en-tête en haut
        assert combo.getpixel((5, combo.height - 5)) == (0, 0, 255)  # pied en bas

    def test_une_seule_bande_rendue_telle_quelle(self):
        seule = Image.new("RGB", (40, 20), (0, 255, 0))
        assert td._empiler_bandes([seule]) is seule


class TestUnAppelParPage:

    def test_tesseract_texte_un_seul_appel_par_page(self):
        if not Config.TESSERACT_TROUVE:
            raise AssertionError("Tesseract requis (présent en CI du projet)")
        scan = _pdf_scan(1)
        doc = fitz.open(scan)
        try:
            with patch('pytesseract.image_to_string', return_value="") as espion:
                td._tesseract_texte(doc[0])
        finally:
            doc.close()
            scan.unlink(missing_ok=True)
        assert espion.call_count == 1   # en-tête + pied en une image, pas un appel par bande
