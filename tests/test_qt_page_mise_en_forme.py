"""Phase 2F F2 — écran Mise en forme Excel (par l'écran) : même sortie qu'avec les fonctions
partagées (reformatter_excel / appliquer_espacements_pdf), fichier d'origine jamais modifié.

L'écran ne réimplémente pas la mise en forme : il appelle le même moteur. On compare donc sa
sortie, cellule par cellule, à celle d'un appel direct. Fichiers fabriqués, dossiers isolés.
"""
import pytest
from openpyxl import Workbook, load_workbook

pytest.importorskip("PySide6")

from trios_qt.application import creer_application  # noqa: E402
from trios_qt.page_mise_en_forme import PageMiseEnForme  # noqa: E402


def _excel_borniers(chemin):
    wb = Workbook()
    ws = wb.active
    ws.title = "Borniers"
    ws.append(["BORNE", "COULEUR", "SIGNAL", "JARRETIERES"])
    for i in range(1, 6):
        ws.append([f"0{i}", "NOIR", f"TC IDPO{i}", f"J{i}"])
    wb.save(chemin)
    return chemin


def _dump(chemin):
    """Valeurs et mise en forme de chaque cellule (pour comparer deux classeurs à l'identique)."""
    wb = load_workbook(chemin)
    etat = {}
    for ws in wb.worksheets:
        for ligne in ws.iter_rows():
            for c in ligne:
                fond = c.fill.fgColor.rgb if c.fill and c.fill.patternType else None
                etat[(ws.title, c.coordinate)] = (
                    c.value, fond, c.font.name, c.font.size, c.font.bold,
                    c.alignment.horizontal, c.alignment.vertical)
    return etat


@pytest.fixture
def page(qtbot):
    creer_application([])

    def _fabrique():
        p = PageMiseEnForme()
        qtbot.addWidget(p)
        return p
    return _fabrique


class TestFormat:

    def test_sortie_identique_a_reformatter_excel(self, page, tmp_path):
        from generer_classeur import reformatter_excel
        src = _excel_borniers(tmp_path / "in.xlsx")
        direct = tmp_path / "direct.xlsx"
        reformatter_excel(src, direct, on_log=lambda *a, **k: None)
        p = page()
        p.champ_excel_a.setText(str(src))
        p.champ_sortie_a.setText(str(tmp_path))
        sortie = p.formater(synchrone=True)
        assert sortie == tmp_path / "in_formaté.xlsx"
        assert _dump(sortie) == _dump(direct)        # cellule par cellule, valeurs + mise en forme

    def test_fichier_d_origine_jamais_modifie(self, page, tmp_path):
        src = _excel_borniers(tmp_path / "in.xlsx")
        avant = src.read_bytes()
        p = page()
        p.champ_excel_a.setText(str(src))
        p.champ_sortie_a.setText(str(tmp_path))
        p.formater(synchrone=True)
        assert src.read_bytes() == avant               # l'original est intact

    def test_fichier_absent_message_sans_lancer(self, page, tmp_path):
        p = page()
        p.champ_excel_a.setText(str(tmp_path / "absent.xlsx"))
        assert p.formater(synchrone=True) is None
        assert p.statut_a.text()


class TestEspacements:

    def _pdf(self, chemin):
        import fitz
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        page.insert_text((72, 72), "BORNE COULEUR SIGNAL")
        doc.save(chemin)
        doc.close()
        return chemin

    def test_sortie_identique_a_appliquer_espacements_pdf(self, page, tmp_path):
        from generer_classeur import appliquer_espacements_pdf
        src = _excel_borniers(tmp_path / "in.xlsx")
        pdf = self._pdf(tmp_path / "src.pdf")
        direct = tmp_path / "direct.xlsx"
        appliquer_espacements_pdf(src, pdf, direct, on_log=lambda *a, **k: None)
        p = page()
        p.champ_excel_b.setText(str(src))
        p.champ_pdf_b.setText(str(pdf))
        p.champ_sortie_b.setText(str(tmp_path))
        sortie = p.espacer(synchrone=True)
        assert sortie == tmp_path / "in_espacé.xlsx"
        # Même moteur, mêmes arguments : même comportement que l'appel direct. Sur ce PDF sans
        # double-espace, appliquer_espacements_pdf n'écrit rien (retour 0) des deux côtés ; si un
        # fichier est produit, il est identique cellule par cellule.
        assert sortie.exists() == direct.exists()
        if direct.exists():
            assert _dump(sortie) == _dump(direct)

    def test_origine_jamais_modifiee(self, page, tmp_path):
        src = _excel_borniers(tmp_path / "in.xlsx")
        pdf = self._pdf(tmp_path / "src.pdf")
        avant = src.read_bytes()
        p = page()
        p.champ_excel_b.setText(str(src))
        p.champ_pdf_b.setText(str(pdf))
        p.champ_sortie_b.setText(str(tmp_path))
        p.espacer(synchrone=True)
        assert src.read_bytes() == avant
