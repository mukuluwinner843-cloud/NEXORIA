# -*- coding: utf-8 -*-
"""
NEXORIA — moteur Pack EXCELLENCE (devoir d'élève) — v1
Même chaîne que le Pack Standard (source -> structure -> corps -> sommaire -> couverture -> fusion),
mais avec le langage graphique Excellence du kit :
  - couverture : double cadre à coins ornés, blason couleur, filets or à losange, icônes + barre or,
  - sommaire : titre marine, filet or, repères or, filets crème,
  - corps : fond parchemin, filets or, lettrine or sur 3 lignes, puces losange or,
            énoncés en carte (barre or + fond crème).
Réutilise l'analyse du texte et la typographie française du moteur Standard.
"""
import re
import html
import sys
from nexoria_engine_standard import *          # parse_source, classify, fr, balance, STYLES, TocDoc, ...
from reportlab.lib.units import cm
from reportlab.platypus import Table, TableStyle, Flowable, PageBreak
import nexoria_polices as P
from nexoria_tables import table_flowables, diagram_flowable
from nexoria_schemas import schema_flowables

PARCHMENT = colors.HexColor("#F8F6F0")
GOLD = colors.HexColor("#B89252")        # corps de texte (charte)
GOLD_C = colors.HexColor("#B4924C")      # couverture / sommaire (scripts du kit)
NAVY = colors.HexColor("#16233F")
SEP_LINE = colors.HexColor("#E3D9C4")
TINT = colors.HexColor("#EFE8D8")
CHARBON = BLACK

GOLD_HEX = "#B89252"
TABLE_PALETTE_EXCELLENCE = {"text": CHARBON, "head_bg": TINT, "grid": SEP_LINE,
                           "grid_w": 0.75, "rule": GOLD}


# --------------------------------------------------------------------------------------
# CORPS
# --------------------------------------------------------------------------------------
LETTRINE_TAILLE = 30        # taille de l'initiale or (pt) : ~2 lignes de texte
LETTRINE_INTERLIGNE = 24    # interligne du seul premier paragraphe, pour éviter le chevauchement


def plain_typo(t):
    return re.sub(r" ([?!:;])", NBSP + r"\1", t)


def cp1252_ok(t):
    try:
        t.encode("cp1252")
        return True
    except UnicodeEncodeError:
        return False


def cap_first(text):
    """v3.12 : première lettre du paragraphe en majuscule (Excellence) : une lettrine ou une
    initiale minuscule est une erreur de présentation, pas un choix de mise en forme."""
    return text[:1].upper() + text[1:] if text[:1].islower() else text


def biblio_markup(text):
    """Bibliographie : le nom d'auteur en capitales (« COQUERY-VIDROVITCH, Catherine ») est mis en gras."""
    m = re.match(r"^([A-ZÀ-ÖØ-ÞŒĚÙÍ][A-ZÀ-ÖØ-ÞŒĚÙÍ'\-\s]+)(,.*)$", text.strip())
    if m:
        return "<b>%s</b>%s" % (html.escape(m.group(1), quote=False), html.escape(m.group(2), quote=False))
    return html.escape(text, quote=False)



# v3.25 : la grande lettre de la lettrine est dessinée comme un CONTOUR (vecteur), pas comme du texte.
# Ainsi l'extracteur ne voit qu'une lettre dans le flux : « L'Amérique… » reste sur une seule ligne.
from fontTools.ttLib import TTFont as _FTFont
from fontTools.pens.basePen import BasePen as _BasePen
from reportlab.pdfbase import pdfmetrics as _pdfmetrics
_GLYPH_CACHE = {}


class _PathPen(_BasePen):
    def __init__(self, glyph_set, path, x0, y0, scale):
        _BasePen.__init__(self, glyph_set)
        self.path, self.x0, self.y0, self.k = path, x0, y0, scale

    def _pt(self, p):
        return self.x0 + p[0] * self.k, self.y0 + p[1] * self.k

    def _moveTo(self, p):
        self.path.moveTo(*self._pt(p))

    def _lineTo(self, p):
        self.path.lineTo(*self._pt(p))

    def _curveToOne(self, p1, p2, p3):
        self.path.curveTo(*(self._pt(p1) + self._pt(p2) + self._pt(p3)))

    def _closePath(self):
        self.path.close()


def draw_glyph_outline(c, ch, x, y, size, font_name, color):
    """Dessine le caractère ch en contour vectoriel, son pied à (x, y), corps `size` pt."""
    key = (font_name, ch)
    if key not in _GLYPH_CACHE:
        fobj = _pdfmetrics.getFont(font_name)
        ft = _FTFont(fobj.face.filename)
        _GLYPH_CACHE[key] = (ft, ft["head"].unitsPerEm)
    ft, upm = _GLYPH_CACHE[key]
    name = ft.getBestCmap()[ord(ch)]
    c.saveState()
    c.setFillColor(color)
    path = c.beginPath()
    pen = _PathPen(ft.getGlyphSet(), path, x, y, size / float(upm))
    ft.getGlyphSet()[name].draw(pen)
    c.drawPath(path, stroke=0, fill=1)
    c.restoreState()
    return ft.getGlyphSet()[name].width * size / float(upm)


class GoldDropCap(Flowable):
    """Lettrine or sur N lignes, texte justifié qui l'enveloppe (logique du kit Excellence).
    Corrections : largeur de la lettrine mesurée sur la vraie lettre, espace insécable respecté,
    espace de 13 pt restitué sous le paragraphe."""

    def __init__(self, text, cap_lines=3, body_size=12, leading=18):
        Flowable.__init__(self)
        # v3.13 : la lettrine ne porte que la lettre ; l'apostrophe reste collée au mot suivant (pas de blanc)
        # v4.3 : « L'Amérique » -> lettrine « L' » (l'apostrophe reste avec la lettre, jamais en début de ligne)
        first, tail = dropcap_split(text)
        self.first = first[:1].upper() + first[1:]
        self.rest = plain_typo(tail.lstrip())
        self.cap_lines = cap_lines
        self.body_size = body_size
        self.leading = leading
        # v3.5 : même police que le corps du paragraphe (plus de Helvetica en dur), espace resserré
        self.font = STYLES["body"].fontName
        # v4.1 : lettrine sur 2 lignes (proportion du modèle professionnel) : haut de la capitale = ligne 1
        self.cap_size = leading * 1.4 + 0.73 * body_size   # v4.2 : proportion du modèle TD
        # v3.27 : retrait calculé avec la MÊME taille que le dessin de la lettre (_cap_em), plus une marge
        self.cap_w = stringWidth(self.first, P.F["serif_b"], self._cap_em())
        self.indent = self.cap_w + 9
        self.spaceAfter = CFG.get("gap", 13)

    def _cap_em(self):
        # taille (pt) pour que la capitale mesure cap_size : hauteur de capitale DejaVu ~0,73 em
        return self.cap_size / 0.73

    def wrap(self, aw, ah):
        self.aw = aw
        words = self.rest.split(" ")
        lines, i, n = [], 0, 0
        while i < len(words):
            limit = aw - self.indent if n < self.cap_lines else aw
            cur, cw = [], 0.0
            while i < len(words):
                ww = stringWidth(words[i] + " ", self.font, self.body_size)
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
        # lettre or dessinée en contour : la hauteur de capitale vaut ~0,72 em
        base = self.total_height - self.leading * 0.82 - self.leading * 1.4  # pied entre les lignes 2 et 3 (v4.2)
        draw_cap_contour(c, self.first, 0, base, self.cap_size, P.F["serif_b"], GOLD)
        c.setFont(self.font, self.body_size)
        c.setFillColor(CHARBON)
        y = self.total_height - self.leading * 0.82
        # v3.22 : la lettre de la lettrine est aussi écrite, en texte invisible, sur la 1re ligne :
        # copier-coller, recherche et lecteurs d'écran retrouvent « L'Amérique » au lieu de « 'Amérique ».
        lettre_w = stringWidth(self.first, self.font, self.body_size)
        t = c.beginText()
        t.setTextRenderMode(3)  # invisible
        t.setFont(self.font, self.body_size)
        t.setTextOrigin(max(0.0, self.indent - lettre_w - 0.5), y)
        t.textOut(self.first)
        t.setTextRenderMode(0)  # remet le mode normal : sinon les lignes suivantes restent invisibles
        c.drawText(t)
        # v3.5 : texte en fer à gauche (comme le reste du corps) : plus d'espaces élargis
        for idx, (ws, limit) in enumerate(self.lines):
            last = idx == len(self.lines) - 1
            x0 = self.indent if idx < self.cap_lines else 0
            width = (self.aw - self.indent) if idx < self.cap_lines else self.aw
            draw_line_justified(c, ws, x0, y, width, self.font, self.body_size, justify=not last)
            y -= self.leading


def gold_initial(text, style):
    """Paragraphe d'une seule ligne : initiale or de 22 pt en ligne (espace sous le bloc restitué)."""
    first, tail = dropcap_split(text)
    first = html.escape(first, quote=False)
    rest = fr(tail.lstrip())
    h = '<font size="%d" face="%s" color="%s">%s</font>%s' % (DC_SIZE, P.F["serif_b"], GOLD_HEX, first, rest)
    st = ParagraphStyle(style.name + "_gdc", parent=style,
                        spaceAfter=style.spaceAfter + (DC_SIZE - style.fontSize))
    return Paragraph(h, st)


def gold_rule(space_before=4, space_after=10, thickness=1.1):
    return HRFlowable(width="100%", thickness=thickness, color=GOLD,
                      spaceBefore=space_before, spaceAfter=space_after, hAlign="LEFT")


def on_page_excellence(canvas, doc):
    t = CFG["running"]
    canvas.saveState()
    canvas.setFillColor(PARCHMENT)
    canvas.rect(0, 0, W, H, fill=1, stroke=0)
    canvas.setFont(P.F["sans"], 8.5)
    canvas.setFillColor(CHARBON)
    canvas.drawString(MARGIN_SIDE, H - MARGIN_TB + 18, t)
    canvas.setStrokeColor(GOLD)
    canvas.setLineWidth(1)
    canvas.line(MARGIN_SIDE, H - MARGIN_TB + 12, W - MARGIN_SIDE, H - MARGIN_TB + 12)
    canvas.setStrokeColor(GREY)
    canvas.setStrokeAlpha(0.35)
    canvas.setLineWidth(0.6)
    canvas.line(MARGIN_SIDE, MARGIN_TB - 18, W - MARGIN_SIDE, MARGIN_TB - 18)
    canvas.setStrokeAlpha(1)
    canvas.setFont(P.F["sans"], 8)
    canvas.setFillColor(GREY)
    canvas.drawString(MARGIN_SIDE, MARGIN_TB - 30, t)
    canvas.setFont(P.F["sans_b"], 8)
    canvas.drawCentredString(W / 2, MARGIN_TB - 30, BRAND_NAME)
    canvas.restoreState()


def pull_quote(text, fw):
    st = ParagraphStyle("quote_x", fontName=P.F["serif_i"], fontSize=12, leading=17.5,
                        textColor=CHARBON, alignment=TA_LEFT)
    t = Table([[Paragraph(fr(text), st)]], colWidths=[fw], spaceBefore=4, spaceAfter=CFG.get("gap", 13))
    t.setStyle(TableStyle([
        ("LINEBEFORE", (0, 0), (0, 0), 2, GOLD),
        ("BACKGROUND", (0, 0), (0, 0), TINT),
        ("LEFTPADDING", (0, 0), (0, 0), 16), ("RIGHTPADDING", (0, 0), (0, 0), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    return t


def formula_card(text, fw):
    st = ParagraphStyle("formula_x", fontName=P.F["serif_i"], fontSize=13.5, leading=20,
                        textColor=CHARBON, alignment=TA_CENTER)
    card_w = 250
    t = Table([[Paragraph(formula_markup(text), st)]], colWidths=[card_w], spaceBefore=4, spaceAfter=10)
    t.hAlign = "CENTER"
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), TINT),
        ("LINEABOVE", (0, 0), (0, 0), 0.9, GOLD), ("LINEBELOW", (0, 0), (0, 0), 0.9, GOLD),
        ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
        ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
    ]))
    t.keepWithNext = 1
    return t


def gold_bullet(text, last):
    st = STYLES["bullet_last" if last else "bullet"]
    return Paragraph('<font face="%s" color="%s">&#9670;</font>&nbsp;&nbsp;%s' % (P.F["serif"], GOLD_HEX, fr(text)), st)


def build_body_excellence(blocks, out_pdf, running_title):
    CFG["running"] = running_title
    doc = TocDoc(out_pdf, pagesize=A4, leftMargin=MARGIN_SIDE, rightMargin=MARGIN_SIDE,
                 topMargin=MARGIN_TB, bottomMargin=MARGIN_TB)
    frame = Frame(MARGIN_SIDE, MARGIN_TB, W - 2 * MARGIN_SIDE, H - 2 * MARGIN_TB, id="main",
                 leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)  # v3.12 : grille exacte
    doc.addPageTemplates([PageTemplate(id="page", frames=[frame], onPage=on_page_excellence)])
    fw = W - 2 * MARGIN_SIDE

    story = []
    st = {"fresh": True}

    def body_style(kwn, indent):
        base = STYLES[("body_indent" if indent else "body") + ("_kwn" if kwn else "")]
        # v3.6 : texte justifié (demande client) ; les espaces sont compensés par la mise en forme
        # v3.23 : fer à gauche (décision client) : aucun trou ni espace élargi, pas de césure
        return ParagraphStyle(base.name + "_exc", parent=base, alignment=(TA_JUSTIFY if OPTIONS["justifie"] else TA_LEFT), hyphenationLang=("fr_FR" if OPTIONS["cesure"] else ""))

    def first_paragraph(text, kwn):
        """Lettrine or sur 2 ou 3 lignes selon la longueur réelle du paragraphe (kit) ;
        initiale or en ligne si le paragraphe tient sur 1 ligne. Corrige un déséquilibre
        visuel : une lettrine calée sur 3 lignes pour un paragraphe qui n'en fait que 2
        laisse un vide disproportionné sous la lettre."""
        # v3.7 : règle unique, sans variante. Pas de lettrine si le paragraphe ouvre par un mot
        # en capitales ou par un caractère non alphabétique ; lettrine sur 2 ou 3 lignes
        # selon la longueur ; un paragraphe d'une seule ligne reste un paragraphe normal.
        plain = (Paragraph(fr(cap_first(text)), body_style(kwn, False)), 46)
        # v3.12 : pas de lettrine si le paragraphe contient du markdown (la lettrine dessine du texte brut)
        if starts_with_caps(text) or not text[:1].isalpha() or "*" in text:
            return plain
        # Harmonisation : une seule taille de lettrine (3 lignes). Un paragraphe trop court
        # pour la porter reste un paragraphe normal, sans variante à 2 lignes.
        if not OPTIONS["lettrine"]:
            return plain
        text = cap_first(text)
        dc = GoldDropCap(text, cap_lines=3)
        dc.wrap(fw, 10000)
        if len(dc.lines) <= 2:
            return plain
        return dc, dc.total_height

    i = 0
    while i < len(blocks):
        b = blocks[i]
        kind, text, kwn = b["kind"], b["text"], b["kwn"]
        if kind == "h1":
            # La bibliographie occupe sa propre page
            if section_kind(text) == "biblio":
                # v3.28 : la bibliographie reste sur une seule page, sans saut forcé (évite une page presque vide)
                story.append(CondPageBreak(7 * cm))
            heading = text.replace(" :", NBSP + ":")
            lines = balance(heading, P.F["serif_b"], 15, fw)
            markup = "<br/>".join(html.escape(l, quote=False) for l in lines)
            nxt = blocks[i + 1] if i + 1 < len(blocks) else None
            first, first_h = (None, 46)
            if nxt and nxt["kind"] == "p" and not nxt.get("nodc"):
                first, first_h = first_paragraph(nxt["text"], nxt["kwn"])
            # titre + filet + premier paragraphe restent ensemble (jamais de titre isolé en bas de page)
            story.append(PageBreak() if b.get("newpage") else CondPageBreak(21 + 19 * len(lines) + 8 + 15 + first_h))
            p = Paragraph(markup, STYLES["h1"])
            p.toc_text = text
            story.append(p)
            story.append(gold_rule())
            st["fresh"] = True
            if first is not None:
                story.append(first)
                st["fresh"] = False
                i += 1          # le paragraphe suivant est déjà posé
        elif kind == "p":
            # Points numérotés (« 4. … ») : pas de retrait de première ligne, alignés sur le texte
            enumere = re.match(r"^\d+[.)]\s", text.strip()) is not None
            story.append(Paragraph(fr(cap_first(text)), body_style(kwn, (not st["fresh"]) and not enumere)))
            st["fresh"] = False
        elif kind == "formula":
            story.append(formula_card(text, fw))
            st["fresh"] = True
        elif kind == "explain":
            story.append(Paragraph(fr(text, explain=True), body_style(False, False)))
            st["fresh"] = False
        elif kind == "bullet":
            last = not (i + 1 < len(blocks) and blocks[i + 1]["kind"] == "bullet")
            story.append(gold_bullet(text, last))
            st["fresh"] = last
        elif kind == "h2":
            from reportlab.lib.styles import ParagraphStyle as _PS
            story.append(Paragraph(fr(text), _PS("h2_nx_x", fontName=P.F["serif_b"], fontSize=12.5, leading=16,
                                                 spaceBefore=12, spaceAfter=5, keepWithNext=1)))
            st["fresh"], st["dc"] = True, False
        elif kind == "box":
            from reportlab.platypus import Table as _T, TableStyle as _TS, Spacer as _Sp
            from reportlab.lib import colors as _c
            from reportlab.lib.styles import ParagraphStyle as _PS
            cell = Paragraph(fr(text), _PS("box_nx_x", fontName=P.F["serif_i"], fontSize=11.5, leading=15, alignment=0))
            t_ = _T([[cell]], colWidths=[fw - 8])
            t_.setStyle(_TS([("BOX", (0, 0), (-1, -1), 0.8, _c.HexColor("#A67C3D")),
                             ("BACKGROUND", (0, 0), (-1, -1), _c.HexColor("#F7F3EA")),
                             ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                             ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
            story.append(_Sp(1, 6)); story.append(t_); story.append(_Sp(1, 6))
            st["fresh"], st["dc"] = True, False
        elif kind == "statement":
            story.append(pull_quote(text, fw))
            st["fresh"] = True
        elif kind == "biblio":
            story.append(Paragraph(biblio_markup(text), biblio_style(text)))
        elif kind == "table":
            d = b["data"]
            story.extend(table_flowables(d["caption"], d["rows"], fw, palette=TABLE_PALETTE_EXCELLENCE))
            st["fresh"] = True
        elif kind == "diagram":
            d = b["data"]
            story.extend(diagram_flowable(d["title"], d["levels"], line_color=GOLD, cap_color=GREY))
            st["fresh"] = True
        elif kind in ("flow", "tree"):
            story.extend(schema_flowables(b["data"], fw, line_color=GOLD, cap_color=GREY))
            st["fresh"] = True
        i += 1

    if is_complete(blocks) and OPTIONS["fin_document"]:
        story.append(Spacer(1, 18))
        story.append(Paragraph("\u2014 Fin du document \u2014", STYLES["closing"]))
    doc.build(story, canvasmaker=NumberedCanvas)
    return doc.toc


# --------------------------------------------------------------------------------------
# SOMMAIRE EXCELLENCE (titre marine, filet or, repères or, filets crème + leaders)
# --------------------------------------------------------------------------------------
EXC_SOM = dict(
    title=NAVY,
    title_rule=GOLD_C,
    title_rule_w=1.3,
    chapter=NAVY,
    item=colors.HexColor("#3A3A3A"),
    page=NAVY,
    sep=SEP_LINE,
    sep_w=0.8,
    marker=GOLD_C,
    marker_w=2.2,
    leaders=True,          # points de conduite élégants (nouveau)
)


def build_sommaire_excellence(entries, out_pdf):
    """Sommaire Excellence : style premium + points de conduite + repères or."""
    return render_sommaire(entries, out_pdf, EXC_SOM)


# --------------------------------------------------------------------------------------
# COUVERTURE EXCELLENCE (école) : double cadre orné, filets or, icônes
# --------------------------------------------------------------------------------------
def render_cover_school_excellence(out_pdf, school_line1, school_line2, year_text, fields, theme_lines,
                                   kit_dir, doc_word="DEVOIR", crest_path=None, qr_url=None, code_qr=None):
    icons = {k: kit_dir + "icon_%s.png" % k for k in ("eleve", "classe", "matiere", "encadreur", "date")}
    logo_path = kit_dir + "nexoria_logo_transparent.png"
    c = canvas_module.Canvas(out_pdf, pagesize=A4)

    def Y(t):
        return H - t

    # ---- cadre : deux filets + coins ornés ----
    outer, inner, cs = 6.5, 13.5, 42
    c.setStrokeColor(NAVY)
    c.setLineWidth(1.1)
    for d in (outer, inner):
        c.line(cs, H - d, W - cs, H - d)
        c.line(cs, d, W - cs, d)
        c.line(d, cs, d, H - cs)
        c.line(W - d, cs, W - d, H - cs)
    c.drawImage(kit_dir + "corner_fret_tl.png", 0, H - cs, cs, cs, mask="auto")
    c.drawImage(kit_dir + "corner_fret_tr.png", W - cs, H - cs, cs, cs, mask="auto")
    c.drawImage(kit_dir + "corner_fret_bl.png", 0, 0, cs, cs, mask="auto")
    c.drawImage(kit_dir + "corner_fret_br.png", W - cs, 0, cs, cs, mask="auto")

    def gold_rule_diamond(t, half_gap=8, half_len=140):
        y = Y(t)
        c.setStrokeColor(GOLD_C)
        c.setLineWidth(1)
        c.line(W / 2 - half_len, y, W / 2 - half_gap, y)
        c.line(W / 2 + half_gap, y, W / 2 + half_len, y)
        d = 4
        c.setFillColor(GOLD_C)
        p = c.beginPath()
        p.moveTo(W / 2, y + d)
        p.lineTo(W / 2 + d, y)
        p.lineTo(W / 2, y - d)
        p.lineTo(W / 2 - d, y)
        p.close()
        c.drawPath(p, fill=1, stroke=0)

    # ---- blason couleur (optionnel : dépend de l'école du client, pas du gabarit NEXORIA) ----
    if crest_path:
        im = Image.open(crest_path)
        cw, ch = im.size
        crest_h = 205
        crest_w = crest_h * cw / ch
        c.drawImage(crest_path, W / 2 - crest_w / 2, Y(22) - crest_h, width=crest_w, height=crest_h, mask="auto")

    c.setFillColor(NAVY)
    c.setFont("Sans", 11)
    c.drawCentredString(W / 2, Y(243), spaced(school_line1))
    c.setFont("Serif-Bold", 26)
    c.drawCentredString(W / 2, Y(273), school_line2)
    gold_rule_diamond(285)

    c.setFillColor(NAVY)
    c.setFont("Serif-Bold", 40)
    c.drawCentredString(W / 2, Y(347), doc_word)
    gold_rule_diamond(360, half_len=100)

    c.setFillColor(NAVY)
    c.setFont("Serif-Italic", 13)
    ty = 384
    for line in theme_lines:
        c.drawCentredString(W / 2, Y(ty), line)
        ty += 17

    box_w, box_h, box_top = 218, 55.5, 414
    c.setStrokeColor(NAVY)
    c.setLineWidth(1)
    c.rect(W / 2 - box_w / 2, Y(box_top) - box_h, box_w, box_h)
    c.setFillColor(GREY)
    c.setFont("Sans-Bold", 9)
    c.drawCentredString(W / 2, Y(box_top + 22), spaced("ANNÉE SCOLAIRE"))
    c.setFillColor(NAVY)
    c.setFont("Serif-Bold", 17)
    c.drawCentredString(W / 2, Y(box_top + 45), year_text)

    # ---- champs : icône + barre or + libellé + valeur + filet or ----
    icon_x, icon_r, bar_x, label_x = 130, 15, 160, 178
    underline_end = W - (icon_x - icon_r)          # symétrique du bord gauche des icônes
    t0, step = 496, 42
    keys = ["eleve", "classe", "matiere", "encadreur", "date"]
    for i, (label, value) in enumerate(fields):
        t = t0 + step * i
        icon_cy_t = t + 7
        c.drawImage(icons[keys[i]], icon_x - icon_r, Y(icon_cy_t) - icon_r, width=icon_r * 2,
                    height=icon_r * 2, mask="auto")
        c.setStrokeColor(GOLD_C)
        c.setLineWidth(1.1)
        c.line(bar_x, Y(icon_cy_t) + 16, bar_x, Y(icon_cy_t) - 16)
        c.setFillColor(GREY)
        c.setFont("Sans-Bold", 8)
        c.drawString(label_x, Y(t), label)
        c.setFillColor(NAVY)
        c.setFont("Sans-Bold", 12)
        c.drawString(label_x, Y(t + 17), value)
        c.setStrokeColor(GOLD_C)
        c.setLineWidth(0.6)
        c.line(label_x, Y(t + 19), underline_end, Y(t + 19))

    # ---- séparateur, devise, logo ----
    dy = Y(708.5)
    c.setStrokeColor(GOLD_C)
    c.setLineWidth(1)
    c.line(W / 2 - 130, dy, W / 2 - 10, dy)
    c.line(W / 2 + 10, dy, W / 2 + 130, dy)
    c.setFillColor(NAVY)
    c.circle(W / 2, dy, 5, fill=1, stroke=0)
    c.setFont("Serif-Italic", 11)
    c.drawCentredString(W / 2, Y(735), "\u00ab L\u2019excellence ne s\u2019improvise pas. Elle s\u2019organise. \u00bb")

    nim = Image.open(logo_path)
    nw, nh = nim.size
    fh = 58
    fw_ = fh * nw / nh
    c.drawImage(logo_path, W / 2 - fw_ / 2, Y(746) - fh, width=fw_, height=fh, mask="auto")
    if qr_url:
        import verification
        verification.dessiner_qr_couverture(c, qr_url, code_qr, W)

    c.showPage()
    c.save()


# --------------------------------------------------------------------------------------
# COUVERTURE TP DE GROUPE — PACK EXCELLENCE (v3.19) : même ordre que le Standard, style or/marine
# --------------------------------------------------------------------------------------
def render_cover_groupe_excellence(out_pdf, entete, school_line1, school_line2, theme_lines, membres,
                                   titulaire, cours, year_text, kit_dir, crest_path=None,
                                   qr_url=None, code_qr=None, date_remise=None):
    logo_path = kit_dir + "nexoria_logo_transparent.png"
    c = canvas_module.Canvas(out_pdf, pagesize=A4)

    def Y(t):
        return H - t

    outer, inner, cs = 6.5, 13.5, 42
    c.setStrokeColor(NAVY)
    c.setLineWidth(1.1)
    for d in (outer, inner):
        c.line(cs, H - d, W - cs, H - d)
        c.line(cs, d, W - cs, d)
        c.line(d, cs, d, H - cs)
        c.line(W - d, cs, W - d, H - cs)
    c.drawImage(kit_dir + "corner_fret_tl.png", 0, H - cs, cs, cs, mask="auto")
    c.drawImage(kit_dir + "corner_fret_tr.png", W - cs, H - cs, cs, cs, mask="auto")
    c.drawImage(kit_dir + "corner_fret_bl.png", 0, 0, cs, cs, mask="auto")
    c.drawImage(kit_dir + "corner_fret_br.png", W - cs, 0, cs, cs, mask="auto")

    def gold_rule_diamond(t, half_gap=8, half_len=140):
        y = Y(t)
        c.setStrokeColor(GOLD_C)
        c.setLineWidth(1)
        c.line(W / 2 - half_len, y, W / 2 - half_gap, y)
        c.line(W / 2 + half_gap, y, W / 2 + half_len, y)
        d = 4
        c.setFillColor(GOLD_C)
        p = c.beginPath()
        p.moveTo(W / 2, y + d)
        p.lineTo(W / 2 + d, y)
        p.lineTo(W / 2, y - d)
        p.lineTo(W / 2 - d, y)
        p.close()
        c.drawPath(p, fill=1, stroke=0)

    c.setFillColor(NAVY)
    ty = 40
    for i, line in enumerate(entete):
        c.setFont("Sans-Bold" if i == 0 else "Sans", 10.5 if i == 0 else 9)
        c.drawCentredString(W / 2, Y(ty), line.upper())
        ty += 14

    if crest_path:
        im = Image.open(crest_path)
        cw, ch = im.size
        crest_h = 160
        crest_w = crest_h * cw / ch
        c.drawImage(crest_path, W / 2 - crest_w / 2, Y(70) - crest_h, width=crest_w, height=crest_h, mask="auto")

    c.setFillColor(NAVY)
    c.setFont("Sans", 10.5)
    c.drawCentredString(W / 2, Y(254), spaced(school_line1))
    c.setFont("Serif-Bold", 24)
    c.drawCentredString(W / 2, Y(282), school_line2)
    gold_rule_diamond(294)

    box_top = 312
    c.setFillColor(GREY)
    c.setFont("Sans-Bold", 8)
    c.drawCentredString(W / 2, Y(box_top + 18), spaced("SUJET"))
    c.setFillColor(NAVY)
    c.setFont("Serif-Italic", 13)
    ty = box_top + 38
    for line in theme_lines:
        c.drawCentredString(W / 2, Y(ty), line)
        ty += 17
    box_bottom = ty + 4
    c.setStrokeColor(NAVY)
    c.setLineWidth(1)
    c.rect(W / 2 - 200, Y(box_bottom), 400, box_bottom - box_top)

    t_label = box_bottom + 32
    c.setFillColor(GREY)
    c.setFont("Sans-Bold", 8)
    c.drawString(130, Y(t_label), spaced("TRAVAIL RÉALISÉ PAR"))
    rows = -(-len(membres) // 3)
    for i, nom in enumerate(membres):
        col, row = divmod(i, rows)
        c.setFillColor(NAVY)
        c.setFont("Sans-Bold", 9.5)
        c.drawString(130 + col * 130, Y(t_label + 20 + row * 15), nom.upper())
    names_bottom = t_label + 20 + (rows - 1) * 15

    underline_end = W - 130
    items = [("TITULAIRE", titulaire), ("COURS", cours)] + ([("DATE DE REMISE", date_remise)] if date_remise else [])
    for k, (label, value) in enumerate(items):
        t = names_bottom + 36 + k * 40
        c.setFillColor(GREY)
        c.setFont("Sans-Bold", 8)
        c.drawString(130, Y(t), label)
        c.setFillColor(NAVY)
        c.setFont("Sans-Bold", 12)
        c.drawString(130, Y(t + 17), value)
        c.setStrokeColor(GOLD_C)
        c.setLineWidth(0.6)
        c.line(130, Y(t + 19), underline_end, Y(t + 19))

    by_ = 652 if date_remise else 628
    bx, by, bw, bh = W / 2 - 115, by_, 230, 48 if date_remise else 58
    c.setStrokeColor(NAVY)
    c.setLineWidth(1)
    c.rect(bx, Y(by) - bh, bw, bh)
    c.setLineWidth(0.4)
    c.rect(bx + 4, Y(by) - bh + 4, bw - 8, bh - 8)
    c.setFillColor(GREY)
    c.setFont("Sans-Bold", 8)
    c.drawCentredString(W / 2, Y(by + 20), spaced("ANNÉE SCOLAIRE"))
    c.setFillColor(NAVY)
    c.setFont("Serif-Bold", 17)
    c.drawCentredString(W / 2, Y(by + 42), year_text)

    dy = Y(708.5)
    c.setStrokeColor(GOLD_C)
    c.setLineWidth(1)
    c.line(W / 2 - 130, dy, W / 2 - 10, dy)
    c.line(W / 2 + 10, dy, W / 2 + 130, dy)
    c.setFillColor(NAVY)
    c.circle(W / 2, dy, 5, fill=1, stroke=0)
    c.setFont("Serif-Italic", 11)
    c.drawCentredString(W / 2, Y(735), "« L’excellence ne s’improvise pas. Elle s’organise. »")
    nim = Image.open(logo_path)
    nw, nh = nim.size
    fh = 58
    fw_ = fh * nw / nh
    c.drawImage(logo_path, W / 2 - fw_ / 2, Y(746) - fh, width=fw_, height=fh, mask="auto")
    if qr_url:
        import verification
        verification.dessiner_qr_couverture(c, qr_url, code_qr, W)

    c.showPage()
    c.save()
