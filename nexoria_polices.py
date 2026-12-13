# -*- coding: utf-8 -*-
"""
NEXORIA v3.12 — registre des polices
====================================
Une seule source de vérité pour le corps du texte, les titres, les en-têtes, les pieds de page
et les sommaires (Standard et Excellence). La couverture garde ses polices de kit.

Options (paramètre « police ») :
  defaut     : Helvetica pour le corps, DejaVu Serif pour les titres (comportement v3.11)
  helvetica  : Helvetica partout (intégrée au PDF)
  times      : Times partout (intégrée au PDF)
  inter      : Inter partout (TTF fournie dans fonts/)
  montserrat : Montserrat partout (TTF fournie dans fonts/)
  futura     : Jost partout (TTF fournie dans fonts/) — Jost est une version libre dessinée
               dans l'esprit de Futura ; Futura elle-même n'est pas libre et n'est pas embarquée.
  garamond   : EB Garamond partout (TTF fournie dans fonts/)

Chaque option définit 6 rôles : sans, sans_b, sans_i (corps), serif, serif_b, serif_i (titres,
citations, formules). Pour les options à famille unique, serif == sans : le choix se voit partout.

État global : F est modifié par apply(). Appeler sous verrou (core.py le fait déjà).
"""
import os

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

FONTS_DIR = os.path.dirname(os.path.abspath(__file__))  # v3.27 : polices à la racine du dépôt (les sous-dossiers ne passent pas à l'envoi sur téléphone)

POLICES_NOMS = ("defaut", "helvetica", "times", "inter", "montserrat", "futura", "garamond", "cambria")
POLICES_LUXE = ("playfair", "cormorant", "bodoni", "caslon", "prata", "gilda", "marcellus", "cinzel", "italiana", "tenor", "forum", "yeseva", "libre_bodoni", "lora", "bellefair")
POLICES_NOMS = POLICES_NOMS + POLICES_LUXE

# Familles TTF : nom interne -> fichiers (regular, bold, italic, bolditalic)
_TTF_FAMILLES = {
    "Inter": ("Inter-Regular.ttf", "Inter-Bold.ttf", "Inter-Italic.ttf", "Inter-BoldItalic.ttf"),
    "Montserrat": ("Montserrat-Regular.ttf", "Montserrat-Bold.ttf", "Montserrat-Italic.ttf",
                   "Montserrat-BoldItalic.ttf"),
    "Jost": ("Jost-Regular.ttf", "Jost-Bold.ttf", "Jost-Italic.ttf", "Jost-BoldItalic.ttf"),
    "Garamond": ("Garamond-Regular.ttf", "Garamond-Bold.ttf", "Garamond-Italic.ttf",
                 "Garamond-BoldItalic.ttf"),
    # Caladea (métriquement compatible Cambria, licence Apache 2.0) : serif sobre pour mémoires
    "Caladea": ("Caladea-Regular.ttf", "Caladea-Bold.ttf", "Caladea-Italic.ttf", "Caladea-BoldItalic.ttf"),
    # v4.3 : polices « de luxe » (Open Font License) — Regular seul, repris pour gras et italique
    "PlayfairDisplay": ("PlayfairDisplay-Regular.ttf", "PlayfairDisplay-Regular.ttf", "PlayfairDisplay-Regular.ttf", "PlayfairDisplay-Regular.ttf"),
    "CormorantGaramond": ("CormorantGaramond-Regular.ttf", "CormorantGaramond-Regular.ttf", "CormorantGaramond-Regular.ttf", "CormorantGaramond-Regular.ttf"),
    "BodoniModa": ("BodoniModa-Regular.ttf", "BodoniModa-Regular.ttf", "BodoniModa-Regular.ttf", "BodoniModa-Regular.ttf"),
    "LibreCaslonText": ("LibreCaslonText-Regular.ttf", "LibreCaslonText-Regular.ttf", "LibreCaslonText-Regular.ttf", "LibreCaslonText-Regular.ttf"),
    "Prata": ("Prata-Regular.ttf", "Prata-Regular.ttf", "Prata-Regular.ttf", "Prata-Regular.ttf"),
    "GildaDisplay": ("GildaDisplay-Regular.ttf", "GildaDisplay-Regular.ttf", "GildaDisplay-Regular.ttf", "GildaDisplay-Regular.ttf"),
    "Marcellus": ("Marcellus-Regular.ttf", "Marcellus-Regular.ttf", "Marcellus-Regular.ttf", "Marcellus-Regular.ttf"),
    "Cinzel": ("Cinzel-Regular.ttf", "Cinzel-Regular.ttf", "Cinzel-Regular.ttf", "Cinzel-Regular.ttf"),
    "Italiana": ("Italiana-Regular.ttf", "Italiana-Regular.ttf", "Italiana-Regular.ttf", "Italiana-Regular.ttf"),
    "TenorSans": ("TenorSans-Regular.ttf", "TenorSans-Regular.ttf", "TenorSans-Regular.ttf", "TenorSans-Regular.ttf"),
    "Forum": ("Forum-Regular.ttf", "Forum-Regular.ttf", "Forum-Regular.ttf", "Forum-Regular.ttf"),
    "YesevaOne": ("YesevaOne-Regular.ttf", "YesevaOne-Regular.ttf", "YesevaOne-Regular.ttf", "YesevaOne-Regular.ttf"),
    "LibreBodoni": ("LibreBodoni-Regular.ttf", "LibreBodoni-Regular.ttf", "LibreBodoni-Regular.ttf", "LibreBodoni-Regular.ttf"),
    "Lora": ("Lora-Regular.ttf", "Lora-Regular.ttf", "Lora-Regular.ttf", "Lora-Regular.ttf"),
    "Bellefair": ("Bellefair-Regular.ttf", "Bellefair-Regular.ttf", "Bellefair-Regular.ttf", "Bellefair-Regular.ttf"),
}

_DISPONIBLE = {}  # nom d'option -> bool (police réellement chargeable sur ce serveur)


def _enregistrer_ttf():
    for fam, fichiers in _TTF_FAMILLES.items():
        noms = ["NX-%s" % fam, "NX-%s-Bold" % fam, "NX-%s-Italic" % fam, "NX-%s-BoldItalic" % fam]
        try:
            for nom, fichier in zip(noms, fichiers):
                pdfmetrics.registerFont(TTFont(nom, os.path.join(FONTS_DIR, fichier)))
            pdfmetrics.registerFontFamily(noms[0], normal=noms[0], bold=noms[1],
                                          italic=noms[2], boldItalic=noms[3])
            _DISPONIBLE[fam] = True
        except Exception:  # fichier absent : l'option concernée est refusée proprement
            _DISPONIBLE[fam] = False


_enregistrer_ttf()


# v3.15 : Helvetica et Times n'étaient pas intégrées au PDF (substituées par la visionneuse : tirets et
# glyphes perdus). Liberation Sans / Serif sont métriquement équivalentes et intégrées.
_LIB = (FONTS_DIR + os.sep) if os.path.exists(os.path.join(FONTS_DIR, "LiberationSans-Regular.ttf")) else "/usr/share/fonts/truetype/liberation/"
for _n, _f in {"Sans": "LiberationSans-Regular.ttf", "Sans-Bold": "LiberationSans-Bold.ttf",
               "Sans-Italic": "LiberationSans-Italic.ttf",
               "Times": "LiberationSerif-Regular.ttf", "Times-Bold": "LiberationSerif-Bold.ttf",
               "Times-Italic": "LiberationSerif-Italic.ttf"}.items():
    if _n not in pdfmetrics.getRegisteredFontNames() and os.path.exists(_LIB + _f):
        pdfmetrics.registerFont(TTFont(_n, _LIB + _f))
pdfmetrics.registerFontFamily("Sans", normal="Sans", bold="Sans-Bold", italic="Sans-Italic", boldItalic="Sans-Italic")
SANS, SANS_B, SANS_I = "Sans", "Sans-Bold", "Sans-Italic"

def _famille_ttf(fam):
    p = "NX-%s" % fam
    return dict(sans=p, sans_b=p + "-Bold", sans_i=p + "-Italic",
                serif=p, serif_b=p + "-Bold", serif_i=p + "-Italic")


POLICES = {
    "defaut": dict(sans=SANS, sans_b=SANS_B, sans_i=SANS_I,
                   serif="Serif", serif_b="Serif-Bold", serif_i="Serif-Italic"),
    "helvetica": dict(sans=SANS, sans_b=SANS_B, sans_i=SANS_I,
                      serif=SANS, serif_b=SANS_B, serif_i=SANS_I),
    "times": dict(sans="Times", sans_b="Times-Bold", sans_i="Times-Italic",
                  serif="Times", serif_b="Times-Bold", serif_i="Times-Italic"),
    "inter": _famille_ttf("Inter"),
    "montserrat": _famille_ttf("Montserrat"),
    "futura": _famille_ttf("Jost"),
    "garamond": _famille_ttf("Garamond"),
    "cambria": _famille_ttf("Caladea"),
    "playfair": _famille_ttf("PlayfairDisplay"),
    "cormorant": _famille_ttf("CormorantGaramond"),
    "bodoni": _famille_ttf("BodoniModa"),
    "caslon": _famille_ttf("LibreCaslonText"),
    "prata": _famille_ttf("Prata"),
    "gilda": _famille_ttf("GildaDisplay"),
    "marcellus": _famille_ttf("Marcellus"),
    "cinzel": _famille_ttf("Cinzel"),
    "italiana": _famille_ttf("Italiana"),
    "tenor": _famille_ttf("TenorSans"),
    "forum": _famille_ttf("Forum"),
    "yeseva": _famille_ttf("YesevaOne"),
    "libre_bodoni": _famille_ttf("LibreBodoni"),
    "lora": _famille_ttf("Lora"),
    "bellefair": _famille_ttf("Bellefair"),
}
_FAMILLE_DE = {"inter": "Inter", "montserrat": "Montserrat", "futura": "Jost", "garamond": "Garamond", "cambria": "Caladea"}
_FAMILLE_DE["playfair"] = "PlayfairDisplay"
_FAMILLE_DE["cormorant"] = "CormorantGaramond"
_FAMILLE_DE["bodoni"] = "BodoniModa"
_FAMILLE_DE["caslon"] = "LibreCaslonText"
_FAMILLE_DE["prata"] = "Prata"
_FAMILLE_DE["gilda"] = "GildaDisplay"
_FAMILLE_DE["marcellus"] = "Marcellus"
_FAMILLE_DE["cinzel"] = "Cinzel"
_FAMILLE_DE["italiana"] = "Italiana"
_FAMILLE_DE["tenor"] = "TenorSans"
_FAMILLE_DE["forum"] = "Forum"
_FAMILLE_DE["yeseva"] = "YesevaOne"
_FAMILLE_DE["libre_bodoni"] = "LibreBodoni"
_FAMILLE_DE["lora"] = "Lora"
_FAMILLE_DE["bellefair"] = "Bellefair"


# Polices de base du moteur Standard (STYLES) -> rôle
_ROLE_DE_BASE = {"Helvetica": "sans", "Helvetica-Bold": "sans_b", "Serif": "serif",
                 "Serif-Bold": "serif_b", "Serif-Italic": "serif_i",
                 # v4.3 : le corps du texte (moteurs Standard et Excellence) utilise « Sans » : il doit suivre la police choisie
                 "Sans": "sans", "Sans-Bold": "sans_b", "Sans-Italic": "sans_i"}

# Police active (rôle -> nom ReportLab). Initialisée sur « defaut ».
F = dict(POLICES["defaut"])
ACTIVE = "defaut"


def disponible(name):
    if name not in POLICES:
        return False
    if name in _FAMILLE_DE:
        return _DISPONIBLE.get(_FAMILLE_DE[name], False)
    return True


def face(role):
    """Nom de police pour une balise <font face=...> au moment du rendu."""
    return F[role]


def apply(name, styles):
    """Applique l'option au dictionnaire de styles ParagraphStyle (fontName) et à F.
    Chaque style part de sa police d'origine : pas de dérive entre deux générations."""
    global ACTIVE
    if name not in POLICES:
        raise ValueError("police inconnue : %r" % name)
    if not disponible(name):
        raise ValueError("police %s indisponible sur ce serveur" % name)
    pol = POLICES[name]
    for k, st in styles.items():
        base = _BASE_DE_STYLE.get(k, st.fontName)
        role = _ROLE_DE_BASE.get(base)
        if role:
            st.fontName = pol[role]
    F.clear()
    F.update(pol)
    ACTIVE = name
    return pol


# Fontname d'origine de chaque style du moteur Standard (mémorisé à l'import, avant tout apply)
_BASE_DE_STYLE = {}


def memoriser_styles(styles):
    for k, st in styles.items():
        _BASE_DE_STYLE[k] = st.fontName
