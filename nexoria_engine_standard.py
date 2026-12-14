# -*- coding: utf-8 -*-
"""
NEXORIA — moteur Pack STANDARD (devoir d'élève) — v1
Reprend les paramètres des scripts du kit (charte, marges, styles, sommaire Standard,
page de garde Standard) et les rend génériques : texte brut -> PDF complet.
Chaîne : source -> structure -> corps -> toc -> sommaire -> page de garde -> fusion.
"""
import os
import re
import html
import json
from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_JUSTIFY, TA_CENTER, TA_LEFT
OPTIONS = {"lettrine": True, "justifie": True, "fin_document": True, "cesure": True}  # réglages de correction automatique (core.produire)

from reportlab.platypus import (
    BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, KeepTogether, CondPageBreak, PageBreak
)
from reportlab.platypus.flowables import HRFlowable, Flowable
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas as canvas_module
from PIL import Image
from pypdf import PdfReader, PdfWriter
import nexoria_polices as P
from reportlab import rl_config as _rlc
_rlc.canvas_basefontname = "Sans"  # v4 : pas de Helvetica non intégrée par défaut
from nexoria_tables import table_flowables, diagram_flowable
from nexoria_schemas import schema_flowables

_FONTS_LIVRES = os.path.dirname(os.path.abspath(__file__)) + os.sep  # v3.28 : polices à la racine (envoi à plat sur téléphone)
# v3.20 : DejaVu et Liberation sont livrées dans fonts/ : le rendu ne dépend plus de ce qui est installé
# sur le serveur (avant, Liberation absente de l'image Docker = repli silencieux sur DejaVu Sans).
FD = _FONTS_LIVRES if os.path.exists(_FONTS_LIVRES + "DejaVuSerif.ttf") else "/usr/share/fonts/truetype/dejavu/"
def _register_serif(name, filename):
    """v3.6.1 : si la variante n'est pas installée sur le serveur (ex. DejaVuSerif-Italic absente de
    l'image Docker avec fonts-dejavu-core), on utilise la version romaine de la même famille au lieu
    de planter au démarrage."""
    path = FD + filename
    if not os.path.exists(path):
        path = FD + "DejaVuSerif.ttf"
    pdfmetrics.registerFont(TTFont(name, path))


_register_serif("Serif", "DejaVuSerif.ttf")
_register_serif("Serif-Bold", "DejaVuSerif-Bold.ttf")
_register_serif("Serif-Italic", "DejaVuSerif-Italic.ttf")
pdfmetrics.registerFontFamily("Serif", normal="Serif", bold="Serif-Bold", italic="Serif-Italic", boldItalic="Serif-Italic")

# v3.15 : police sans-serif EMBARQUÉE (Liberation Sans, métriquement équivalente à Helvetica).
# Avant : Helvetica non intégrée au PDF, donc substituée par la visionneuse (tirets, glyphes perdus).
_LIB = _FONTS_LIVRES if os.path.exists(_FONTS_LIVRES + "LiberationSans-Regular.ttf") else "/usr/share/fonts/truetype/liberation/"
_SANS = {"Sans": "LiberationSans-Regular.ttf", "Sans-Bold": "LiberationSans-Bold.ttf",
         "Sans-Italic": "LiberationSans-Italic.ttf", "Sans-BoldItalic": "LiberationSans-BoldItalic.ttf"}
for _n, _f in _SANS.items():
    if os.path.exists(_LIB + _f):
        pdfmetrics.registerFont(TTFont(_n, _LIB + _f))
    else:
        pdfmetrics.registerFont(TTFont(_n, FD + ("DejaVuSans-Bold.ttf" if "Bold" in _n else "DejaVuSans.ttf")))
pdfmetrics.registerFontFamily("Sans", normal="Sans", bold="Sans-Bold", italic="Sans-Italic", boldItalic="Sans-BoldItalic")

W, H = A4
BLACK = colors.HexColor("#1C1C1C")
GREY = colors.HexColor("#666666")
LIGHT_GREY = colors.HexColor("#AFAFAF")
GREY_LINE = colors.HexColor("#CFCFCF")

BRAND_NAME = "NEXORIA"
MARGIN_TB = 70.9      # 2,5 cm
MARGIN_SIDE = 82
COVER_PAGES = 2       # page de garde + sommaire
NBSP = "\u00a0"

CFG = {"running": "", "gap": 13, "cover_pages": 2, "tail_pages": 1}

# --------------------------------------------------------------------------------------
# 1. LECTURE DE LA SOURCE
# --------------------------------------------------------------------------------------
META_KEYS = {
    "Établissement": "etab", "Nom de l’élève": "eleve", "Classe": "classe",
    "Année scolaire": "annee", "Matière": "matiere", "Titulaire": "titulaire",
    "Thème": "theme", "Travail demandé": "travail", "Date de remise": "date",
}


def parse_source(path):
    raw = open(path, encoding="utf-8").read()
    lines = [l.strip() for l in raw.split("\n") if l.strip()]
    k = next(i for i, l in enumerate(lines) if l.startswith("INTRODUCTION"))
    head, body = lines[:k], lines[k:]
    meta, title_block = {}, []
    for l in head:
        m = re.match(r"^([^:]{2,30}?)\s*:\s*(.+)$", l)
        if m and m.group(1) in META_KEYS:
            meta[META_KEYS[m.group(1)]] = m.group(2).strip()
        else:
            title_block.append(l)
    return meta, title_block, body


SECTION_WORDS = ("BIBLIOGRAPHIE", "RÉFÉRENCES", "ANNEXE")


def is_h1(l):
    if re.match(r"^[IVXLCDM]+\.\s+\S", l) and l == l.upper():
        return True
    if re.match(r"^(INTRODUCTION|CONCLUSION)( G[ÉE]N[ÉE]RALE)?$", l):   # v3.20 : variante « GÉNÉRALE »
        return True
    # « BIBLIOGRAPHIE » peut être précédé/suivi d'un qualificatif ("PETITE
    # BIBLIOGRAPHIE INDICATIVE", "RÉFÉRENCES BIBLIOGRAPHIQUES"...) : on cherche le
    # mot n'importe où dans une ligne entièrement capitale et assez courte pour
    # être un titre plutôt qu'une phrase.
    # « CONCLUSION DE L'ANNEXE » : sous-partie d'une annexe, pas un titre de premier niveau
    if l.startswith("CONCLUSION") and "ANNEXE" in l:
        return False
    return l == l.upper() and len(l) <= 60 and any(w in l for w in SECTION_WORDS)


def section_kind(h):
    if "BIBLIOGRAPHIE" in h or "RÉFÉRENCES" in h:
        return "biblio"
    if "ANNEXE" in h:
        return "annexe"
    return "body"


def is_formula(l):
    return " = " in l and len(l) <= 45 and not l.endswith(".")


def classify(lines):
    """`lines` : chaînes normales, ou dicts {"special": "table"/"diagram", ...}
    déjà isolés par nexoria_tables.extract_special_blocks()."""
    out = []
    sect = "body"
    for l in lines:
        if isinstance(l, dict):
            out.append({"kind": l["special"], "text": "", "kwn": False, "sect": sect,
                       "newpage": False, "nodc": True, "data": l})
            continue
        prev = out[-1] if out else None
        # v3.6 : un titre coupé sur deux lignes dans le source (« I. L'HÉRITAGE TERRITORIAL ET » puis
        # « ADMINISTRATIF ») : la suite en capitales est recollée au titre au lieu de devenir un
        # paragraphe commençant par des majuscules isolées.
        if (prev and prev["kind"] == "h1" and not re.match(r"^(INTRODUCTION|CONCLUSION)", prev["text"])
                and l == l.upper() and any(ch.isalpha() for ch in l) and not is_h1(l)
                and not l.endswith((".", ":", "?", "!", ";")) and len(l) <= 70):
            prev["text"] = prev["text"] + " " + l
            continue
        after_colon = bool(prev) and prev["text"].endswith(":") and prev["kind"] == "p"
        if is_h1(l):
            k = "h1"
            sect = section_kind(l)
        elif sect == "body" and re.match(r"^\d\.\d{1,2}\s+[A-ZÀ-Ý]", l) and len(l) <= 130:
            k = "h2"  # v3.14 : sous-titre « 1.2 Titre »
        elif sect == "body" and l.startswith("Repère"):
            k = "box"  # v3.14 : encadré
        elif sect == "body" and prev and (prev["text"].endswith(":") or prev["kind"] == "bullet") and re.match(r"^[^:]{3,90} : \S", l) and l[0].isupper():
            k = "bullet"  # v3.14 : élément de liste « Titre : texte »
        elif sect == "biblio":
            k = "biblio"
        elif is_formula(l):
            k = "formula"
        elif after_colon and l[0].islower():
            k = "bullet"
        elif prev and prev["kind"] == "bullet" and l[0].islower():
            k = "bullet"
        elif after_colon and l[0].isupper():
            k = "statement"
        elif l.startswith("où "):
            k = "explain"
        else:
            k = "p"
        out.append({"kind": k, "text": l, "kwn": False, "sect": sect,
                    "newpage": k == "h1" and sect == "annexe", "nodc": sect == "annexe"})
        if after_colon and k in ("formula", "bullet", "statement"):
            prev["kwn"] = True
        if prev and prev["kind"] == "formula" and k == "explain":
            prev["kwn"] = True
    return out


# --------------------------------------------------------------------------------------
# 2. TYPOGRAPHIE FRANÇAISE
# --------------------------------------------------------------------------------------
STOP = {"de", "des", "du", "et", "la", "le", "les", "un", "une", "à", "au", "aux", "en",
        "dans", "sur", "par", "pour", "leurs", "leur", "son", "sa", "ses", "ou", "ni",
        "qui", "que", "ce", "cet", "cette", "d’", "l’"}


def balance(text, font, size, maxw):
    """Coupe un titre en 2 lignes équilibrées (sans finir une ligne sur un mot-outil)."""
    if stringWidth(text, font, size) <= maxw:
        return [text]
    words = text.split(" ")
    best = None
    for k in range(1, len(words)):
        l1, l2 = " ".join(words[:k]), " ".join(words[k:])
        w1, w2 = stringWidth(l1, font, size), stringWidth(l2, font, size)
        if w1 > maxw or w2 > maxw:
            continue
        last = words[k - 1].lower()
        pen = 10000 if (last in STOP or len(last) <= 2) else 0
        score = max(w1, w2) + pen
        if best is None or score < best[0]:
            best = (score, l1, l2)
    return [best[1], best[2]] if best else [text]


def nbsp_rules(t):
    t = re.sub(r" ([?!:;])", NBSP + r"\1", t)          # espace insécable avant ? ! : ;
    t = re.sub(r"(\d) (kg/m³|Pa\b)", r"\1" + NBSP + r"\2", t)
    return t


def wrap_glyphs(t):
    """Caractères absents de Helvetica (ex. lettres grecques) -> police Serif italique."""
    out = []
    for ch in t:
        try:
            ch.encode("cp1252")
            out.append(ch)
        except UnicodeEncodeError:
            out.append('<font face="%s">%s</font>' % (P.F["serif_i"], ch))
    return "".join(out)


def italic_symbols(t):
    """Symboles physiques des lignes « où … » en italique (P, F, S, m, V, ρ, P0…)."""
    def repl(m):
        tok = m.group(0)
        tok = re.sub(r"^([A-Za-z])(\d)$", r"\1<sub>\2</sub>", tok)
        return '<font face="%s">%s</font>' % (P.F["serif_i"], tok)
    pat = r"(?<=où )[A-Za-z]\d?(?= )|(?<=, )[A-Za-z]\d?(?= )|(?<= et )[A-Za-z]\d?(?= )"
    return re.sub(pat, repl, t)


def sup_rules(t):
    """Exposants Unicode (², ³) : non rendus par les polices de base -> balise <super>."""
    for ch, d in (("¹", "1"), ("²", "2"), ("³", "3")):
        t = t.replace(ch, "<super>%s</super>" % d)
    return t


def md_inline(t):
    """v3.12 : **gras** et *italique* (markdown) convertis en balises ; sans effet sur le reste."""
    t = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"<b>\1</b>", t)
    t = re.sub(r"(?<![\*\w])\*(?=\S)(.+?)(?<=\S)\*(?![\*\w])", r"<i>\1</i>", t)
    return t


def fr(text, explain=False):
    t = html.escape(text, quote=False)
    t = md_inline(t)
    t = wrap_glyphs(t)
    t = nbsp_rules(t)
    t = sup_rules(t)
    if explain:
        t = italic_symbols(t)
    return t


def formula_markup(text):
    t = html.escape(text, quote=False)
    return re.sub(r"\b([A-Za-z])(\d)\b", r"\1<sub>\2</sub>", t)


# --------------------------------------------------------------------------------------
# 3. CORPS DE TEXTE (styles = kit Standard : noir & blanc)
# --------------------------------------------------------------------------------------
# v3.22 : pas de césure. Les mots ne sont jamais coupés par un tiret ; les espaces de la justification
# restent légèrement plus larges sur quelques lignes (choix de présentation demandé).
_CESURE = {}


def _body_style(name, indent=False, kwn=False, **kw):
    base = dict(fontName="Sans", fontSize=12, leading=18, textColor=BLACK,
                alignment=(TA_JUSTIFY if OPTIONS["justifie"] else TA_LEFT), hyphenationLang=("fr_FR" if OPTIONS["cesure"] else ""), spaceAfter=13, allowOrphans=0, allowWidows=0,
                keepWithNext=1 if kwn else 0, **_CESURE)
    if indent:
        base["firstLineIndent"] = 16
    base.update(kw)
    return ParagraphStyle(name, **base)


STYLES = {
    "h1": ParagraphStyle("H1TOC", fontName="Serif-Bold", fontSize=15, leading=19,
                         textColor=BLACK, spaceBefore=21, spaceAfter=8),
    "body": _body_style("body"),
    "body_kwn": _body_style("body_kwn", kwn=True),
    "body_indent": _body_style("body_indent", indent=True),
    "body_indent_kwn": _body_style("body_indent_kwn", indent=True, kwn=True),
    "formula": ParagraphStyle("formula", fontName="Serif-Italic", fontSize=13.5, leading=20,
                              textColor=BLACK, alignment=TA_CENTER, spaceBefore=4,
                              spaceAfter=10, keepWithNext=1),
    "quote": ParagraphStyle("quote", fontName="Serif-Italic", fontSize=12, leading=17.5,
                            textColor=BLACK, alignment=TA_LEFT, leftIndent=14,
                            spaceBefore=4, spaceAfter=13),
    "bullet": ParagraphStyle("bullet", fontName="Sans", fontSize=12, leading=18,
                             textColor=BLACK, leftIndent=16, firstLineIndent=-16,
                             spaceAfter=6, alignment=TA_LEFT, allowOrphans=0, allowWidows=0),
    "bullet_last": ParagraphStyle("bullet_last", fontName="Sans", fontSize=12, leading=18,
                                  textColor=BLACK, leftIndent=16, firstLineIndent=-16,
                                  spaceAfter=13, alignment=TA_LEFT, allowOrphans=0, allowWidows=0),
    "biblio": ParagraphStyle("biblio", fontName="Sans", fontSize=11, leading=16.5,
                             textColor=BLACK, alignment=TA_LEFT, leftIndent=22,
                             firstLineIndent=-22, spaceAfter=12, allowOrphans=0, allowWidows=0),
    "biblio_plain": ParagraphStyle("biblio_plain", fontName="Sans", fontSize=11, leading=16.5,
                                   textColor=BLACK, alignment=TA_LEFT, leftIndent=0,
                                   firstLineIndent=0, spaceAfter=12, allowOrphans=0, allowWidows=0),
    "closing": ParagraphStyle("closing", fontName="Sans", fontSize=9, leading=13,
                              textColor=GREY, alignment=TA_CENTER),
}


P.memoriser_styles(STYLES)


def plain_rule(space_before=4, space_after=10, thickness=0.8):
    return HRFlowable(width="100%", thickness=thickness, color=BLACK,
                      spaceBefore=space_before, spaceAfter=space_after, hAlign="LEFT")


DC_SIZE = 22
DROPCAP_OR = colors.HexColor("#B89252")  # or de la lettrine (modèle TD)


def starts_with_caps(text):
    """Paragraphe qui ouvre par un mot en capitales (« LE BATEAU… ») : pas de lettrine, sinon la
    lettre est coupée du mot (« L E BATEAU »)."""
    words = text.split()
    return bool(words) and len(words[0]) >= 2 and words[0].isupper()


def dropcap_split(text):
    """Lettrine : « L'Amérique » -> lettrine « L' » (l'apostrophe reste avec la lettre, comme en typographie française)."""
    m = re.match(r"^([A-Za-zÀ-ÖØ-öø-ÿ]['\u2019])(.*)$", text, re.S)
    if m:
        return m.group(1), m.group(2)
    return text[0], text[1:]


_FONT_CONTOUR_CACHE = {}


def draw_line_justified(c, words, x0, y, width, font, size, justify):
    """Dessine une ligne de mots ; si justify, les espaces sont réparties pour toucher les deux bords."""
    if not justify or len(words) < 2:
        c.drawString(x0, y, " ".join(words))
        return
    natural = sum(stringWidth(w, font, size) for w in words)
    gap = (width - natural) / (len(words) - 1)
    x = x0
    for w in words:
        c.drawString(x, y, w)
        x += stringWidth(w, font, size) + gap


def draw_cap_contour(c, s, x, base, cap_h, font_name, color):
    """Dessine la lettrine s (lettre + apostrophe éventuelle) en contour vectoriel, hauteur de capitale cap_h.
    Retourne la largeur occupée."""
    from fontTools.ttLib import TTFont as _FT
    from fontTools.pens.basePen import BasePen as _BP
    fobj = pdfmetrics.getFont(font_name)
    if font_name not in _FONT_CONTOUR_CACHE:
        ft = _FT(fobj.face.filename)
        _FONT_CONTOUR_CACHE[font_name] = (ft, ft["head"].unitsPerEm, getattr(ft["OS/2"], "sCapHeight", 0) or 0.73 * ft["head"].unitsPerEm)
    ft, upm, capu = _FONT_CONTOUR_CACHE[font_name]
    size = cap_h / (capu / float(upm))           # taille pour que la capitale mesure cap_h
    k = size / float(upm)

    class _Pen(_BP):
        def __init__(self, gs, path, x0):
            _BP.__init__(self, gs)
            self.path, self.x0 = path, x0
        def _pt(self, p):
            return self.x0 + p[0] * k, base + p[1] * k
        def _moveTo(self, p):
            self.path.moveTo(*self._pt(p))
        def _lineTo(self, p):
            self.path.lineTo(*self._pt(p))
        def _curveToOne(self, p1, p2, p3):
            self.path.curveTo(*(self._pt(p1) + self._pt(p2) + self._pt(p3)))
        def _closePath(self):
            self.path.close()

    cmap = ft.getBestCmap()
    gs = ft.getGlyphSet()
    c.saveState()
    c.setFillColor(color)
    xx = x
    for ch in s:
        name = cmap[ord(ch)]
        path = c.beginPath()
        gs[name].draw(_Pen(gs, path, xx))
        c.drawPath(path, stroke=0, fill=1)
        xx += gs[name].width * k
    c.restoreState()
    return xx - x


class DropCapStd(Flowable):
    """Lettrine noire sur 3 lignes, texte justifié qui l'enveloppe (Pack Standard)."""

    def __init__(self, text, style, fw, cap_lines=3, color=None):
        Flowable.__init__(self)
        self.first, rest = dropcap_split(text)
        self.rest = rest.lstrip()
        self.cap_lines = cap_lines
        self.color = color or BLACK   # Standard : lettrine noire (pack noir et blanc, v3.28)
        self.font = style.fontName
        self.size = style.fontSize
        self.leading = style.leading
        # v4.2 : proportion du modèle TD : haut de la capitale = haut de la ligne 1, pied entre les lignes 2 et 3
        self.cap_h = self.leading * 1.4 + 0.73 * self.size
        self.cap_font = P.F["serif_b"]
        self.indent = stringWidth(self.first, self.cap_font, self.cap_h / 0.73) + 9
        self.spaceAfter = style.spaceAfter
        self.fw = fw

    def wrap(self, aw, ah):
        self.aw = aw
        words = self.rest.split(" ")
        lines, i, n = [], 0, 0
        while i < len(words):
            limit = (aw - self.indent) if n < self.cap_lines else aw
            cur, cw = [], 0.0
            while i < len(words):
                ww = stringWidth(words[i] + " ", self.font, self.size)
                if cur and cw + ww > limit:
                    break
                cur.append(words[i])
                cw += ww
                i += 1
            lines.append((cur, limit))
            n += 1
        self.lines = lines
        self.total_height = max(len(lines), self.cap_lines) * self.leading
        return (aw, self.total_height)

    def draw(self):
        c = self.canv
        y1 = self.total_height - self.leading * 0.82           # ligne 1
        base = y1 - self.leading * 1.4                         # pied de la capitale (v4.2)
        draw_cap_contour(c, self.first, 0, base, self.cap_h, self.cap_font, self.color)
        c.setFont(self.font, self.size)
        c.setFillColor(BLACK)   # le texte reste noir ; seule la lettrine est or
        # lettre aussi écrite en texte invisible : copier-coller et recherche gardent « L'Amérique »
        lw = stringWidth(self.first, self.font, self.size)
        t = c.beginText()
        t.setTextRenderMode(3)
        t.setFont(self.font, self.size)
        t.setTextOrigin(max(0.0, self.indent - lw - 0.5), y1)
        t.textOut(self.first)
        t.setTextRenderMode(0)
        c.drawText(t)
        y = y1
        for idx, (ws, limit) in enumerate(self.lines):
            last = idx == len(self.lines) - 1
            x0 = self.indent if idx < self.cap_lines else 0
            width = (self.aw - self.indent) if idx < self.cap_lines else self.aw
            draw_line_justified(c, ws, x0, y, width, self.font, self.size, justify=not last)
            y -= self.leading


def dropcap_or_para(text, style, fw):
    if not OPTIONS["lettrine"]:
        return Paragraph(fr(text), style)
    """Lettrine 3 lignes si le paragraphe est assez long et sans balisage ; sinon paragraphe normal."""
    if starts_with_caps(text) or not text[:1].isalpha() or any(ch in text for ch in "*<>&"):
        return Paragraph(fr(text), style)
    dc = DropCapStd(text, style, fw)
    dc.wrap(fw, 10000)
    if len(dc.lines) <= 2:
        return Paragraph(fr(text), style)
    return dc


def simple_dropcap(text, style):
    """Lettrine simple du kit (initiale 22 pt en ligne). ReportLab cale la 1re ligne sur la
    taille de la lettrine : le bloc de texte descend de (22 - 12) = 10 pt dans sa boîte, ce qui
    mangeait l'espace sous le paragraphe. On le restitue ici (le kit d'origine l'ignorait)."""
    first, tail = dropcap_split(text)
    rest = fr(tail.lstrip())
    html_ = '<font size="%d" face="%s">%s</font>%s' % (DC_SIZE, P.F["serif_b"], html.escape(first, quote=False), rest)
    dc_style = ParagraphStyle(style.name + "_dc", parent=style,
                              spaceAfter=style.spaceAfter + (DC_SIZE - style.fontSize))
    return Paragraph(html_, dc_style)


def on_page(canvas, doc):
    t = CFG["running"]
    canvas.saveState()
    canvas.setFillColor(colors.white)
    canvas.rect(0, 0, W, H, fill=1, stroke=0)
    canvas.setFont(P.F["sans"], 8.5)
    canvas.setFillColor(BLACK)
    canvas.drawString(MARGIN_SIDE, H - MARGIN_TB + 18, t)
    canvas.setStrokeColor(BLACK)
    canvas.setLineWidth(0.8)
    canvas.line(MARGIN_SIDE, H - MARGIN_TB + 12, W - MARGIN_SIDE, H - MARGIN_TB + 12)
    canvas.setStrokeColor(GREY)
    canvas.setLineWidth(0.6)
    canvas.line(MARGIN_SIDE, MARGIN_TB - 18, W - MARGIN_SIDE, MARGIN_TB - 18)
    canvas.setFont(P.F["sans"], 8)
    canvas.setFillColor(GREY)
    canvas.drawString(MARGIN_SIDE, MARGIN_TB - 30, t)
    canvas.setFont(P.F["sans_b"], 8)
    canvas.drawCentredString(W / 2, MARGIN_TB - 30, BRAND_NAME)
    canvas.restoreState()


_ENTREE_BIBLIO_RE = re.compile(r"^[A-ZÀ-Ý][A-ZÀ-Ý'\-]+,\s")


def biblio_style(text):
    """Retrait de suspension seulement pour une entrée « NOM, Prénom » ; paragraphe simple sinon."""
    return STYLES["biblio"] if _ENTREE_BIBLIO_RE.match(text.strip()) else STYLES["biblio_plain"]


class NumberedCanvas(canvas_module.Canvas):
    def __init__(self, *args, **kwargs):
        canvas_module.Canvas.__init__(self, *args, **kwargs)
        self._saved_page_states = []

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self.setFont(P.F["sans"], 8)
            self.setFillColor(GREY)
            self.drawRightString(W - MARGIN_SIDE, MARGIN_TB - 30,
                                 "Page %d sur %d" % (self._pageNumber + CFG["cover_pages"], total + CFG["cover_pages"] + CFG.get("tail_pages", 0)))
            canvas_module.Canvas.showPage(self)
        canvas_module.Canvas.save(self)


class TocDoc(BaseDocTemplate):
    def __init__(self, *a, **k):
        BaseDocTemplate.__init__(self, *a, **k)
        self.toc = []

    def afterFlowable(self, f):
        def visit(fl):
            if isinstance(fl, KeepTogether):
                for c in fl._content:
                    visit(c)
            elif isinstance(fl, Paragraph) and fl.style.name == "H1TOC":
                self.toc.append({"level": 0, "text": getattr(fl, "toc_text", fl.getPlainText()),
                                 "page": self.page})
        visit(f)


def build_body(blocks, out_pdf, running_title):
    CFG["running"] = running_title
    doc = TocDoc(out_pdf, pagesize=A4, leftMargin=MARGIN_SIDE, rightMargin=MARGIN_SIDE,
                 topMargin=MARGIN_TB, bottomMargin=MARGIN_TB)
    frame = Frame(MARGIN_SIDE, MARGIN_TB, W - 2 * MARGIN_SIDE, H - 2 * MARGIN_TB, id="main",
                 leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)  # v3.12 : grille exacte
    doc.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=on_page)])
    fw = W - 2 * MARGIN_SIDE

    story = []
    st = {"fresh": True, "dc": False}

    def body_style(kwn, indent):
        return STYLES[("body_indent" if indent else "body") + ("_kwn" if kwn else "")]

    for i, b in enumerate(blocks):
        kind, text, kwn = b["kind"], b["text"], b["kwn"]
        if kind == "h1":
            plain = text
            heading = plain.replace(" :", NBSP + ":")
            lines = balance(heading, P.F["serif_b"], 15, fw)
            markup = "<br/>".join(html.escape(l, quote=False) for l in lines)
            # place minimale pour éviter un titre isolé : espace avant + titre + filet + 2 lignes de texte
            story.append(PageBreak() if b.get("newpage") else CondPageBreak(21 + 19 * len(lines) + 8 + 15 + 46))
            p = Paragraph(markup, STYLES["h1"])
            p.toc_text = plain
            story.append(p)
            story.append(plain_rule())
            st["fresh"], st["dc"] = True, b.get("sect", "body") == "body"
        elif kind == "p":
            dc_here = st["dc"] and not starts_with_caps(text)
            st["dc"] = False
            if dc_here:
                story.append(dropcap_or_para(text, body_style(kwn, False), fw))
            else:
                story.append(Paragraph(fr(text), body_style(kwn, not st["fresh"])))
            st["fresh"] = False
        elif kind == "formula":
            story.append(Paragraph(formula_markup(text), STYLES["formula"]))
            st["fresh"], st["dc"] = True, False
        elif kind == "explain":
            story.append(Paragraph(fr(text, explain=True), body_style(False, False)))
            st["fresh"], st["dc"] = False, False
        elif kind == "bullet":
            last = not (i + 1 < len(blocks) and blocks[i + 1]["kind"] == "bullet")
            story.append(Paragraph("-&nbsp;&nbsp;" + fr(text),
                                   STYLES["bullet_last" if last else "bullet"]))
            st["fresh"], st["dc"] = last, False
        elif kind == "statement":
            story.append(Paragraph(fr(text), STYLES["quote"]))
            st["fresh"], st["dc"] = True, False
        elif kind == "h2":
            story.append(Paragraph(fr(text), ParagraphStyle("h2_nx", fontName="Serif-Bold", fontSize=12.5, leading=16,
                                                            spaceBefore=12, spaceAfter=5, keepWithNext=1)))
            st["fresh"], st["dc"] = True, False
        elif kind == "box":
            from reportlab.platypus import Table, TableStyle
            from reportlab.lib import colors as _c
            cell = Paragraph(fr(text), ParagraphStyle("box_nx", fontName="Serif-Italic", fontSize=11.5, leading=15,
                                                      alignment=4))
            t_ = Table([[cell]], colWidths=[fw - 8])
            t_.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, _c.HexColor("#666666")),
                                    ("BACKGROUND", (0, 0), (-1, -1), _c.HexColor("#FFFFFF")),
                                    ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                                    ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
            story.append(Spacer(1, 6)); story.append(t_); story.append(Spacer(1, 6))
            st["fresh"], st["dc"] = True, False
        elif kind == "biblio":
            story.append(Paragraph(fr(text), biblio_style(text)))
        elif kind == "table":
            d = b["data"]
            story.extend(table_flowables(d["caption"], d["rows"], fw))
            st["fresh"], st["dc"] = True, False
        elif kind == "diagram":
            d = b["data"]
            story.extend(diagram_flowable(d["title"], d["levels"]))
            st["fresh"], st["dc"] = True, False
        elif kind in ("flow", "tree"):
            story.extend(schema_flowables(b["data"], fw))
            st["fresh"], st["dc"] = True, False

    if is_complete(blocks) and OPTIONS["fin_document"]:
        story.append(Spacer(1, 18))
        story.append(Paragraph("\u2014 Fin du document \u2014", STYLES["closing"]))
    doc.build(story, canvasmaker=NumberedCanvas)
    return doc.toc


# --------------------------------------------------------------------------------------
# 4. SOMMAIRE (variante Standard : titre gras, filets gris, pages exactes)
# --------------------------------------------------------------------------------------
ROW_H = 20
SOM_TOP = H - 135          # 1re ligne de titre
SOM_BOTTOM = 45
RULE_RATIO = 16.5 / 40.0   # position du filet entre deux entrées (centré)


def som_chapter_lines(text, limit=58):
    if len(text) <= limit:
        return [text]
    # v3.15.1 : deux lignes équilibrées (on coupe au mot qui minimise la plus longue ligne),
    # au lieu d'un retour greedy qui laissait un seul mot (« TECHNIQUES ») sur la 2e ligne.
    mots = text.split()
    meilleur = None
    for k in range(1, len(mots)):
        a, b = " ".join(mots[:k]), " ".join(mots[k:])
        if len(a) <= limit and len(b) <= limit:
            if meilleur is None or max(len(a), len(b)) < meilleur[0]:
                meilleur = (max(len(a), len(b)), [a, b])
    if meilleur:
        return meilleur[1]
    lines, cur = [], ""
    for w in text.split():
        if len((cur + " " + w).strip()) <= limit:
            cur = (cur + " " + w).strip()
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    if len(lines) > 1 and not re.search(r"\w", lines[-1]):   # « : » seul sur une ligne
        lines[-2] = lines[-2] + " " + lines.pop()
    return lines


def som_groups(entries, cover_pages):
    groups = []
    for e in entries:
        page = e["page"] + cover_pages
        if e["level"] == 0:
            groups.append({"chapter": e["text"].replace(NBSP, " "), "items": [], "solo_page": str(page)})
        else:
            groups[-1]["items"].append((e["text"], str(page)))
            groups[-1]["solo_page"] = None
    for g in groups:
        g["clines"] = som_chapter_lines(g["chapter"])
    return groups


def som_layout(groups, s_default=40.0, s_min=30.0):
    """Sommaire adaptatif : espacement normal (40 pt) ; resserré jusqu'à 30 pt si nécessaire ;
    au-delà, le sommaire continue sur une 2e page. Jamais de débordement."""
    span = SOM_TOP - SOM_BOTTOM
    hs = [ROW_H * (len(g["clines"]) + len(g["items"]) - 1) for g in groups]
    n = len(groups)
    if n == 0:
        return [[]], s_default
    s_max = (span - sum(hs)) / (max(n - 1, 0) + RULE_RATIO)
    if s_max >= s_min:
        return [groups], min(s_default, s_max)
    # Pas assez de place sur une page, même à 30 pt : le sommaire continue sur plusieurs pages,
    # avec l'espacement minimal (30 pt) pour limiter le nombre de pages.
    s = s_min
    a = RULE_RATIO * s
    pages, cur, sh = [], [], 0.0
    for g, h in zip(groups, hs):
        ext = sh + h + len(cur) * s + a
        if cur and ext > span:
            pages.append(cur)
            cur, sh = [], 0.0
        cur.append(g)
        sh += h
    pages.append(cur)
    return pages, s


def needs_sommaire(blocks, min_headings=4):
    """Un sommaire sert à naviguer un document à plusieurs sections : sous ce seuil
    (devoir court, 1-3 parties), il n'apporte rien. Convention : au moins 4 titres
    de niveau 1 (Introduction/parties/Conclusion comprises)."""
    return sum(1 for b in blocks if b["kind"] == "h1") >= min_headings


def sommaire_pages(blocks):
    """Nombre de pages de sommaire, connu AVANT de composer le corps (pour numéroter les pages)."""
    entries = [{"level": 0, "text": b["text"], "page": 0} for b in blocks if b["kind"] == "h1"]
    pages, _ = som_layout(som_groups(entries, 0))
    return len(pages)


# Styles de sommaire
# - Standard  : sobre, filets gris, hiérarchie claire
# - Excellence: titre marine, filet or, repères or verticaux, filets crème
STD_SOM = dict(
    title=BLACK, title_rule=BLACK, title_rule_w=1.0,
    chapter=BLACK, item=colors.HexColor("#333333"), page=BLACK,
    sep=GREY_LINE, sep_w=0.7, marker=None, marker_w=0,
    leaders=False,          # points de conduite (……) désactivés en Standard
)

# Excellence (défini aussi dans le moteur Excellence, repris ici pour cohérence)
EXC_SOM_BASE = dict(
    title=colors.HexColor("#16233F"),
    title_rule=colors.HexColor("#B4924C"),
    title_rule_w=1.3,
    chapter=colors.HexColor("#16233F"),
    item=colors.HexColor("#3A3A3A"),
    page=colors.HexColor("#16233F"),
    sep=colors.HexColor("#E3D9C4"),
    sep_w=0.8,
    marker=colors.HexColor("#B4924C"),
    marker_w=2.2,
    leaders=True,           # points de conduite élégants en Excellence
)


def _draw_leaders(c, x_start, x_end, y, color, gap=3.2):
    """Points de conduite discrets entre le titre et le numéro de page."""
    c.setFillColor(color)
    x = x_start
    while x < x_end - 2:
        c.circle(x, y + 1.5, 0.55, fill=1, stroke=0)
        x += gap


def render_sommaire(entries, out_pdf, style):
    """
    Sommaire adaptatif NEXORIA (Standard ou Excellence).
    - Espacement intelligent (40 → 30 pt) puis multi-page si nécessaire
    - Option leaders (points de conduite) pour un rendu plus académique
    - Repères verticaux or en mode Excellence
    """
    groups = som_groups(entries, CFG["cover_pages"])
    pages, s = som_layout(groups)
    a = RULE_RATIO * s
    c = canvas_module.Canvas(out_pdf, pagesize=A4)
    left_x, text_x, page_x = 69, 243, 528
    use_leaders = style.get("leaders", False)

    for pi, pg in enumerate(pages):
        # Titre
        c.setFillColor(style["title"])
        c.setFont(P.F["sans_b"], 28)
        c.drawString(left_x, H - 90, "SOMMAIRE")
        if pi > 0:
            c.setFont(P.F["sans"], 11)
            c.setFillColor(GREY)
            c.drawString(left_x + stringWidth("SOMMAIRE", P.F["sans_b"], 28) + 10,
                         H - 90, "(suite)")
        c.setStrokeColor(style["title_rule"])
        c.setLineWidth(style["title_rule_w"])
        c.line(left_x, H - 100, page_x, H - 100)

        y = SOM_TOP
        for g in pg:
            cl = g["clines"]
            # Repère vertical (Excellence)
            if style.get("marker") is not None:
                c.setStrokeColor(style["marker"])
                c.setLineWidth(style["marker_w"])
                c.line(left_x - 14, y + 4,
                       left_x - 14, y - ROW_H * (len(cl) - 1) - 10)

            # Chapitre (niveau 1)
            c.setFillColor(style["chapter"])
            c.setFont(P.F["sans_b"], 11)
            cy = y
            for line in cl:
                c.drawString(left_x, cy, line)
                if g["solo_page"] and line == cl[-1]:
                    if use_leaders:
                        tw = stringWidth(line, P.F["sans_b"], 11)
                        _draw_leaders(c, left_x + tw + 8, page_x - 22, cy,
                                      colors.HexColor("#C8C0B0"))
                    c.setFillColor(style["page"])
                    c.drawRightString(page_x, cy, g["solo_page"])
                    c.setFillColor(style["chapter"])
                cy -= ROW_H

            # Sous-entrées (niveau 2)
            iy = cy
            for text, page in g["items"]:
                c.setFont(P.F["sans"], 10.5)
                c.setFillColor(style["item"])
                c.drawString(text_x, iy, text)
                if use_leaders:
                    tw = stringWidth(text, P.F["sans"], 10.5)
                    _draw_leaders(c, text_x + tw + 6, page_x - 22, iy,
                                  colors.HexColor("#D0C8B8"))
                c.setFillColor(style["page"])
                c.setFont(P.F["sans_b"], 10.5)
                c.drawRightString(page_x, iy, page)
                iy -= ROW_H

            last_baseline = y - ROW_H * (len(cl) + len(g["items"]) - 1)
            rule_y = last_baseline - a
            c.setStrokeColor(style["sep"])
            c.setLineWidth(style["sep_w"])
            c.line(left_x, rule_y, page_x, rule_y)
            y = rule_y - (s - a)
        c.showPage()
    c.save()
    return len(pages)


def build_sommaire(entries, out_pdf):
    return render_sommaire(entries, out_pdf, STD_SOM)


# --------------------------------------------------------------------------------------
# 5. PAGE DE GARDE STANDARD (école) — géométrie du kit, 3 chevauchements corrigés
# --------------------------------------------------------------------------------------
def spaced(s):
    return "   ".join(" ".join(w) for w in s.split())


def render_cover_school_standard(out_pdf, school_line1, school_line2, year_text, fields,
                                 theme_lines, crest_path, logo_path, doc_word="DEVOIR", qr_url=None, code_qr=None,
                                 membres=None):
    c = canvas_module.Canvas(out_pdf, pagesize=A4)

    def Y(t):  # t = distance depuis le haut de la page
        return H - t

    m = 24
    c.setStrokeColor(BLACK)
    c.setLineWidth(0.8)
    c.rect(m, m, W - 2 * m, H - 2 * m)

    def rule(t, half):
        c.setStrokeColor(LIGHT_GREY)
        c.setLineWidth(0.8)
        c.line(W / 2 - half, Y(t), W / 2 + half, Y(t))

    # blason : détaché du cadre (dans le kit, il touchait le filet supérieur)
    if crest_path:
        im = Image.open(crest_path)
        cw, ch = im.size
        crest_h = 186
        crest_w = crest_h * cw / ch
        c.drawImage(crest_path, W / 2 - crest_w / 2, Y(40) - crest_h, width=crest_w,
                    height=crest_h, mask="auto")

    c.setFillColor(BLACK)
    c.setFont("Sans", 11)
    c.drawCentredString(W / 2, Y(243), spaced(school_line1))
    c.setFont("Serif-Bold", 26)
    c.drawCentredString(W / 2, Y(273), school_line2)
    rule(285, 140)

    c.setFont("Serif-Bold", 40)
    c.drawCentredString(W / 2, Y(347), doc_word)
    rule(360, 100)

    # thème du devoir (présent dans le texte source, absent du gabarit d'origine)
    c.setFont("Serif-Italic", 13)
    ty = 384
    for line in theme_lines:
        c.drawCentredString(W / 2, Y(ty), line)
        ty += 17

    box_w, box_h, box_top = 218, 55.5, 414
    c.setStrokeColor(BLACK)
    c.setLineWidth(1)
    c.rect(W / 2 - box_w / 2, Y(box_top) - box_h, box_w, box_h)
    c.setFillColor(GREY)
    c.setFont("Sans-Bold", 9)
    c.drawCentredString(W / 2, Y(box_top + 22), spaced("ANNÉE SCOLAIRE"))
    c.setFillColor(BLACK)
    c.setFont("Serif-Bold", 17)
    c.drawCentredString(W / 2, Y(box_top + 45), year_text)

    label_x = 130
    underline_end = W - label_x          # symétrique : le kit s'arrêtait sur le cadre
    t0, span = 496, 168   # span = emprise des 5 champs d'origine (garde l'équilibre si moins de champs)
    if membres:
        # v3.16 : TP de groupe — bloc « PAR » en 3 colonnes (nom seul), puis les champs espacés
        c.setFillColor(GREY)
        c.setFont("Sans-Bold", 8)
        c.drawString(label_x, Y(496), "PAR")
        col_w = (W - label_x - 130) / 3
        rows = -(-len(membres) // 3)
        for i, nom in enumerate(membres):
            col, row = divmod(i, rows)
            x = label_x + col * col_w
            ty_ = 512 + row * 15
            c.setFillColor(BLACK)
            c.setFont("Sans-Bold", 9.5)
            c.drawString(x, Y(ty_), nom.upper())
        t0, span = 600, 80
    step = span / (len(fields) - 1) if len(fields) > 1 else 0
    for i, (label, value) in enumerate(fields):
        t = t0 + step * i
        c.setFillColor(GREY)
        c.setFont("Sans-Bold", 8)
        c.drawString(label_x, Y(t), label)
        c.setFillColor(BLACK)
        c.setFont("Sans-Bold", 12)
        c.drawString(label_x, Y(t + 17), value)
        c.setStrokeColor(LIGHT_GREY)
        c.setLineWidth(0.6)
        c.line(label_x, Y(t + 19), underline_end, Y(t + 19))

    c.setStrokeColor(LIGHT_GREY)
    c.setLineWidth(0.8)
    c.line(W / 2 - 130, Y(708.5), W / 2 + 130, Y(708.5))
    c.setFillColor(BLACK)
    c.setFont("Serif-Italic", 11)
    c.drawCentredString(W / 2, Y(735), "\u00ab L\u2019excellence ne s\u2019improvise pas. Elle s\u2019organise. \u00bb")

    # logo NEXORIA : remonté pour rester à l'intérieur du cadre (il le chevauchait)
    nim = Image.open(logo_path)
    nw, nh = nim.size
    fh = 52
    fw_ = fh * nw / nh
    c.drawImage(logo_path, W / 2 - fw_ / 2, Y(746) - fh, width=fw_, height=fh, mask="auto")
    if qr_url:
        import verification
        verification.dessiner_qr_couverture(c, qr_url, code_qr, W)

    c.showPage()
    c.save()



# --------------------------------------------------------------------------------------
# 5 bis. COUVERTURE TP DE GROUPE (v3.17) — ordre exigé : en-tête ministère, blason et école,
# sujet, travail réalisé par (noms), titulaire, cours, année scolaire en encadré « mémoire ».
# --------------------------------------------------------------------------------------
def render_cover_groupe_standard(out_pdf, entete, school_line1, school_line2, theme_lines, membres,
                                 titulaire, cours, year_text, crest_path, logo_path,
                                 qr_url=None, code_qr=None, date_remise=None):
    c = canvas_module.Canvas(out_pdf, pagesize=A4)

    def Y(t):
        return H - t

    m = 24
    c.setStrokeColor(BLACK)
    c.setLineWidth(0.8)
    c.rect(m, m, W - 2 * m, H - 2 * m)

    def rule(t, half):
        c.setStrokeColor(LIGHT_GREY)
        c.setLineWidth(0.8)
        c.line(W / 2 - half, Y(t), W / 2 + half, Y(t))

    # en-tête officiel : texte seul, sans armoiries
    # en-tête en capitales, sur le modèle des mémoires : première ligne en gras, suivantes plus petites
    c.setFillColor(BLACK)
    ty = 44
    for i, line in enumerate(entete):
        c.setFont("Sans-Bold" if i == 0 else "Sans", 10.5 if i == 0 else 9)
        c.drawCentredString(W / 2, Y(ty), line.upper())
        ty += 14

    # blason
    if crest_path:
        im = Image.open(crest_path)
        cw, ch = im.size
        crest_h = 160
        crest_w = crest_h * cw / ch
        c.drawImage(crest_path, W / 2 - crest_w / 2, Y(74) - crest_h, width=crest_w,
                    height=crest_h, mask="auto")

    c.setFillColor(BLACK)
    c.setFont("Sans", 10.5)
    c.drawCentredString(W / 2, Y(258), spaced(school_line1))
    c.setFont("Serif-Bold", 24)
    c.drawCentredString(W / 2, Y(286), school_line2)
    rule(298, 140)

    # sujet (encadré)
    box_top = 316
    c.setFillColor(GREY)
    c.setFont("Sans-Bold", 8)
    c.drawCentredString(W / 2, Y(box_top + 18), spaced("SUJET"))
    c.setFillColor(BLACK)
    c.setFont("Serif-Italic", 13)
    ty = box_top + 38
    for line in theme_lines:
        c.drawCentredString(W / 2, Y(ty), line)
        ty += 17
    box_bottom = ty + 4
    c.setStrokeColor(BLACK)
    c.setLineWidth(0.8)
    c.rect(W / 2 - 200, Y(box_bottom), 400, box_bottom - box_top)

    # travail réalisé par : noms seuls, trois colonnes
    t_label = box_bottom + 32
    c.setFillColor(GREY)
    c.setFont("Sans-Bold", 8)
    c.drawString(130, Y(t_label), spaced("TRAVAIL RÉALISÉ PAR"))
    rows = -(-len(membres) // 3)
    col_w = 130
    x0 = 130
    for i, nom in enumerate(membres):
        col, row = divmod(i, rows)
        c.setFillColor(BLACK)
        c.setFont("Sans-Bold", 9.5)
        c.drawString(x0 + col * col_w, Y(t_label + 20 + row * 15), nom.upper())
    names_bottom = t_label + 20 + (rows - 1) * 15

    # titulaire puis cours : libellé, valeur, filet
    underline_end = W - 130
    items = [("TITULAIRE", titulaire), ("COURS", cours)] + ([("DATE DE REMISE", date_remise)] if date_remise else [])
    for k, (label, value) in enumerate(items):
        t = names_bottom + 36 + k * 40
        c.setFillColor(GREY)
        c.setFont("Sans-Bold", 8)
        c.drawString(130, Y(t), label)
        c.setFillColor(BLACK)
        c.setFont("Sans-Bold", 12)
        c.drawString(130, Y(t + 17), value)
        c.setStrokeColor(LIGHT_GREY)
        c.setLineWidth(0.6)
        c.line(130, Y(t + 19), underline_end, Y(t + 19))

    # année scolaire : encadré double, façon mémoire
    by_ = 652 if date_remise else 628
    bx, by, bw, bh = W / 2 - 115, by_, 230, 48 if date_remise else 58
    c.setStrokeColor(BLACK)
    c.setLineWidth(0.9)
    c.rect(bx, Y(by) - bh, bw, bh)
    c.setLineWidth(0.4)
    c.rect(bx + 4, Y(by) - bh + 4, bw - 8, bh - 8)
    c.setFillColor(GREY)
    c.setFont("Sans-Bold", 8)
    c.drawCentredString(W / 2, Y(by + 20), spaced("ANNÉE SCOLAIRE"))
    c.setFillColor(BLACK)
    c.setFont("Serif-Bold", 17)
    c.drawCentredString(W / 2, Y(by + 42), year_text)

    rule(708.5, 130)
    c.setFillColor(BLACK)
    c.setFont("Serif-Italic", 11)
    c.drawCentredString(W / 2, Y(735), "\u00ab L\u2019excellence ne s\u2019improvise pas. Elle s\u2019organise. \u00bb")
    nim = Image.open(logo_path)
    nw, nh = nim.size
    fh = 52
    fw_ = fh * nw / nh
    c.drawImage(logo_path, W / 2 - fw_ / 2, Y(746) - fh, width=fw_, height=fh, mask="auto")
    if qr_url:
        import verification
        verification.dessiner_qr_couverture(c, qr_url, code_qr, W)

    c.showPage()
    c.save()


# --------------------------------------------------------------------------------------
# 6. FUSION + MÉTADONNÉES
# --------------------------------------------------------------------------------------
def merge(parts, out_pdf, title, author, pack="standard"):
    """Fusionne les parties et pose les métadonnées correctes selon le pack."""
    w = PdfWriter()
    for p in parts:
        for page in PdfReader(p).pages:
            w.add_page(page)
    producer = "NEXORIA — Pack Excellence" if pack == "excellence" else "NEXORIA — Pack Standard"
    w.add_metadata({
        "/Title": title,
        "/Author": author,
        "/Creator": "NEXORIA",
        "/Producer": producer,
        "/Subject": "Document académique généré par NEXORIA",
    })
    with open(out_pdf, "wb") as f:
        w.write(f)


# --------------------------------------------------------------------------------------
# 7. FIN DE DOCUMENT, ÉQUILIBRAGE DE LA DERNIÈRE PAGE, RAPPORT DE REVUE
# --------------------------------------------------------------------------------------
def is_complete(blocks):
    """Le document est considéré comme terminé s'il se ferme sur une conclusion, une bibliographie
    ou des annexes. Sinon on n'affiche PAS « Fin du document » (texte peut-être incomplet)."""
    h1 = [b for b in blocks if b["kind"] == "h1"]
    return bool(h1) and (h1[-1]["text"].startswith("CONCLUSION") or h1[-1].get("sect") in ("biblio", "annexe"))


def review_report(blocks):
    h1 = [b["text"] for b in blocks if b["kind"] == "h1"]
    notes = []
    if not any(t.startswith("CONCLUSION") for t in h1):
        notes.append("REQUIRES_REVIEW : aucune CONCLUSION détectée (texte peut-être incomplet)")
    if not any(section_kind(t) == "biblio" for t in h1):
        notes.append("INFO : aucune bibliographie fournie (rien n'a été inventé)")
    if not any(section_kind(t) == "annexe" for t in h1):
        notes.append("INFO : aucune annexe fournie")
    return notes


def set_gap(g):
    """Espace entre paragraphes (13 pt de référence) : seul réglage autorisé pour équilibrer les pages."""
    CFG["gap"] = g
    for k in ("body", "body_kwn", "body_indent", "body_indent_kwn", "bullet_last", "quote"):
        STYLES[k].spaceAfter = g


def last_page_fill(pdf_path):
    import pdfplumber
    with pdfplumber.open(pdf_path) as pdf:
        n = len(pdf.pages)
        ws = pdf.pages[-1].crop((0, MARGIN_TB - 2, W, H - MARGIN_TB + 2)).extract_words()
        if not ws:
            return n, 0.0
        return n, (max(w["bottom"] for w in ws) - MARGIN_TB) / (H - 2 * MARGIN_TB)


def build_balanced(builder, blocks, out_pdf, running, min_fill=0.35,
                   gaps=(13, 12.5, 13.5, 12, 14, 11.5, 14.5)):
    """Évite une dernière page presque vide (« page orpheline ») sans rien ajouter ni agrandir le texte :
    on ne fait varier que l'espace entre paragraphes (±1,5 pt autour de 13 pt), uniformément sur tout le document."""
    tries = []
    for g in gaps:
        set_gap(g)
        toc = builder(blocks, out_pdf, running)
        n, fill = last_page_fill(out_pdf)
        tries.append((g, n, round(fill, 2)))
        if n <= 1 or fill >= min_fill:
            return toc, g, tries
    set_gap(13)
    toc = builder(blocks, out_pdf, running)
    return toc, 13, tries
