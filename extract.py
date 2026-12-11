# -*- coding: utf-8 -*-
"""
NEXORIA — extraction du texte d'un document déposé (.docx ou .pdf)
=====================================================================
Ce module LIT le texte existant du document, sans rien rédiger ni compléter.
Il renvoie :
  - le texte découpé en paragraphes (pour le moteur de mise en page) ;
  - la liste des titres que le moteur reconnaît ;
  - la liste des titres probables (style « Titre ») qu'il ne reconnaît PAS,
    pour que la personne qui valide puisse corriger avant la génération.
"""
import io
import re

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph

import nexoria_engine_standard as std
import nexoria_structure
from nexoria_tables import paragraphs_from_markdown

MAX_BYTES = 15 * 1024 * 1024
HEADING_STYLE_RE = re.compile(r"^(Heading|Titre)\s*\d*$", re.I)
PAGE_FOOTER_RE = re.compile(r"^Page \d+ sur \d+$")
TOC_STYLE_RE = re.compile(r"^(TOC|Table des mati)", re.I)
TOC_MARKER_RE = re.compile(r"^(SOMMAIRE|TABLE DES MATI\u00c8RES|TABLE DES MATIERES)$", re.I)
TRAILING_PAGE_RE = re.compile(r"\s\d+$")
# Un PDF produit par NEXORIA (renvoyé en entrée) porte sa couverture, son sommaire,
# un en-tête courant et un pied de page « NOM NEXORIA Page n sur N » : rien de tout cela n'est du texte.
# « GÉOGRAPHIE NEXORIA Page 2 sur 15 GÉOGRAPHIE » : pied de page (et en-tête répété) collé à une ligne de texte.
FOOTER_INLINE_RE = re.compile(
    r"(?:(?P<h>[A-ZÀ-Ý][A-ZÀ-Ý' -]{2,40}?)\s+)?NEXORIA\s+Page\s+\d+\s+sur\s+\d+(?:\s+(?P=h))?")
FIN_DOC_RE = re.compile(r"^[\u2014\u2013-]\s*Fin\s+du\s+document\s*[\u2014\u2013-]$", re.I)
INTRO_RE = re.compile(r"^INTRODUCTION$")
FIN_DOC_INLINE_RE = re.compile(r"[\u2014\u2013-]\s*Fin\s+du\s+document\s*[\u2014\u2013-]")
PREFIX_MARK_RE = re.compile(r"SOMMAIRE|NEXORIA|DEVOIR|ÉLÈVE|ELEVE", re.I)
END_PUNCT = (".", ":", "?", "!", "\u00bb")


import unicodedata

# Caractères invisibles ou de contrôle : ils cassent la mise en page (espaces fantômes, lettres
# « avalées ») sans rien apporter au texte. Les espaces insécables sont ramenées à des espaces
# normales : le moteur remet ses propres espaces insécables avant « : » et « ; ».
INVISIBLE_RE = re.compile("[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f\u00ad\u200b-\u200d\u2060\ufeff]")
MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
TABLE_CAPTION_RE = re.compile(r"^Tableau\s+\d+\s*[\u2014\u2013-]", re.I)
INTRO_TITLE_RE = re.compile(r"^INTRODUCTION$", re.I)
CONCL_TITLE_RE = re.compile(r"^CONCLUSION$", re.I)


def nettoyer(texte):
    """Normalise le texte d'entrée (Unicode NFC, espaces, caractères invisibles). Ne change aucun mot."""
    t = unicodedata.normalize("NFC", texte or "")
    t = t.replace("\ufeff", "").replace("\r\n", "\n").replace("\r", "\n")
    t = t.replace("\u00a0", " ").replace("\u202f", " ")
    t = INVISIBLE_RE.sub("", t)
    lines = [MULTI_SPACE_RE.sub(" ", l).strip() for l in t.split("\n")]
    t = "\n".join(lines)
    return re.sub(r"\n{3,}", "\n\n", t).strip()


def diagnostics(paras, nb_car):
    """Avertissements lisibles avant génération. Ils n'empêchent pas la génération : ils signalent
    ce qui demande une vérification humaine (titres absents, tableaux aplatis, texte très court)."""
    avis = []
    titres = [p for p in paras if std.is_h1(p)]
    if not any(INTRO_TITLE_RE.match(t) for t in titres):
        avis.append("Aucune section INTRODUCTION reconnue : vérifie que le titre est écrit seul sur sa ligne.")
    if not any(CONCL_TITLE_RE.match(t) for t in titres):
        avis.append("Aucune section CONCLUSION reconnue : vérifie que le titre est écrit seul sur sa ligne.")
    if len(titres) < 2:
        avis.append("Moins de deux titres reconnus : le sommaire et la structure risquent d'être incomplets.")
    nb_tab = sum(1 for p in paras if TABLE_CAPTION_RE.match(p))
    if nb_tab:
        avis.append("%d tableau(x) détecté(s) : leur contenu peut apparaître en lignes de texte si le "
                    "document source n'a pas de vrai tableau (.docx). Vérifie avant de valider." % nb_tab)
    if nb_car < 800:
        avis.append("Texte très court (%d caractères) : vérifie qu'il s'agit bien du devoir complet." % nb_car)
    return avis


class ExtractionError(Exception):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.status_code = status_code


def _cell_text(cell):
    return " ".join(p.text.strip() for p in cell.paragraphs if p.text.strip())


def docx_to_text(data):
    """Renvoie (texte, titres_suspects). Respecte l'ordre réel : paragraphes et tableaux."""
    try:
        doc = Document(io.BytesIO(data))
    except Exception:
        raise ExtractionError("Fichier Word illisible : format .docx attendu.", 422)

    blocks, suspects = [], []
    for child in doc.element.body.iterchildren():
        tag = child.tag.split("}")[-1]
        if tag == "p":
            p = Paragraph(child, doc)
            t = p.text.strip()
            if not t:
                continue
            style = (p.style.name or "") if p.style is not None else ""
            if TOC_STYLE_RE.match(style):
                continue  # table des matières générée par Word : elle sera refaite par NEXORIA
            blocks.append(t)
            if HEADING_STYLE_RE.match(style) and not std.is_h1(t):
                suspects.append(t)
        elif tag == "tbl":
            table = Table(child, doc)
            for row in table.rows:
                cells = [_cell_text(c) for c in row.cells]
                # une cellule fusionnée apparaît plusieurs fois : on ne la répète pas
                cells = [c for i, c in enumerate(cells) if i == 0 or c != cells[i - 1]]
                if any(cells):
                    blocks.append(" | ".join(cells))
    return "\n\n".join(blocks), suspects


def _drop_toc(lines):
    """Supprime le bloc « SOMMAIRE » d'un PDF : ses lignes portent des numéros de page
    et ne doivent pas être prises pour le corps du texte. Le corps commence au premier
    titre sans numéro de page en fin de ligne."""
    marks = [i for i, l in enumerate(lines) if TOC_MARKER_RE.match(l)]
    if not marks:
        return lines
    start = marks[0]
    body = None
    for j in range(start + 1, len(lines)):
        if std.is_h1(lines[j]) and not TRAILING_PAGE_RE.search(lines[j]):
            body = j
            break
    if body is None:
        return lines
    return lines[:start] + lines[body:]


def _running_headers(page_lines):
    """En-têtes courants : une ligne courte en capitales qui revient en tête ou en pied de 3 pages ou plus."""
    counts = {}
    for pl in page_lines:
        for l in set(pl[:2] + pl[-2:]):
            if l.isupper() and len(l) <= 40:
                counts[l] = counts.get(l, 0) + 1
    return {l for l, c in counts.items() if c >= 3}


def _drop_before_body(lines):
    """Si ce qui précède l'INTRODUCTION est une couverture ou un sommaire (marques NEXORIA/SOMMAIRE),
    on repart de l'INTRODUCTION : couverture et sommaire seront refaits par le moteur."""
    for i, l in enumerate(lines):
        if INTRO_RE.match(l) and not TRAILING_PAGE_RE.search(l):
            prefix = lines[:i]
            if prefix and any(PREFIX_MARK_RE.search(x) for x in prefix):
                return lines[i:]
            return lines
    return lines


DEBUT_CERTIFICAT_RE = re.compile(
    r"V\s?[ÉE]\s?R\s?I\s?F\s?I\s?C\s?A\s?T\s?I\s?O\s?N\s+D\s?U\s+D\s?O\s?C\s?U\s?M\s?E\s?N\s?T"
    r"|C\s?E\s?R\s?T\s?I\s?F\s?I\s?C\s?A\s?T\s+D\s?E\s+V\s?[ÉE]\s?R"
    r"|Code\s*:\s*NX-\d{4}-\d{4}-|Scannez le QR code")
TABLE_SENTINEL = "\x01TAB\x01"
ROMAN_NUM_HEAD_RE = re.compile(r"^(?:[IVX]+|\d{1,2})\.\s+\S")
ANY_HEAD_START_RE = re.compile(r"^(?:[IVX]+|\d{1,2}|[A-Z])\.\s")


def _table_rows(table):
    """Lignes « a | b » d'un tableau détecté ; vide si ce n'est pas un vrai tableau
    (au moins 2 lignes, 2 colonnes, et une majorité de cellules renseignées)."""
    rows = table.extract() or []
    rows = [[re.sub(r"\s+", " ", (c or "")).strip() for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if len(rows) < 2 or max(len(r) for r in rows) < 2:
        return []
    cells = [c for r in rows for c in r]
    if sum(1 for c in cells if c) < 0.6 * len(cells):
        return []
    return [" | ".join(r) for r in rows]


def _page_lines_with_tables(pg):
    """Texte d'une page, avec les vrais tableaux sortis en lignes « a | b » repérées par un marqueur.
    Le texte de chaque tableau est exclu du flux normal : plus de cellules recollées aux paragraphes."""
    try:
        tables = []
        for t in pg.find_tables():
            rows = _table_rows(t)
            if rows:
                tables.append((t.bbox, rows))
    except Exception:
        tables = []
    if not tables:
        return (pg.extract_text() or "").split("\n")
    tables.sort(key=lambda x: x[0][1])
    out, y = [], 0.0
    for (x0, top, x1, bottom), rows in tables:
        if top > y + 1:
            zone = pg.crop((0, y, pg.width, top))
            out.extend((zone.extract_text() or "").split("\n"))
        out.extend(TABLE_SENTINEL + r for r in rows)
        y = bottom
    if y < pg.height - 1:
        zone = pg.crop((0, y, pg.width, pg.height))
        out.extend((zone.extract_text() or "").split("\n"))
    return out


LISTE_ETIQ_MAX = 60


def _est_etiquette(p):
    return (len(p) <= LISTE_ETIQ_MAX and "\n" not in p and "|" not in p and not p.endswith(END_PUNCT)
            and not std.is_h1(p) and not TABLE_CAPTION_RE.match(p) and not ANY_HEAD_START_RE.match(p)
            and not re.match(r"^[-\u2022*]\s", p))


def _listes_d_etiquettes(paras):
    """Une suite d'au moins 4 étiquettes courtes (légendes d'un schéma dessiné) devient un titre suivi
    d'une liste à puces : plus lisible qu'un bloc de mots et jamais recollée à un paragraphe."""
    out, i = [], 0
    while i < len(paras):
        j = i
        while j < len(paras) and _est_etiquette(paras[j]):
            j += 1
        if j - i >= 4:
            out.append(paras[i])
            out.extend("- " + x for x in paras[i + 1:j])
        else:
            out.extend(paras[i:j] if j > i else [paras[i]])
            j = max(j, i + 1)
        i = j if j > i else i + 1
    return out



def pdf_to_text(data):
    """Renvoie le texte d'un PDF à texte sélectionnable. Les PDF scannés ne sont pas gérés."""
    import pdfplumber
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            page_texts = []
            for pg in pdf.pages:
                plain = pg.extract_text() or ""
                m = DEBUT_CERTIFICAT_RE.search(plain)
                if m:
                    # bloc de vérification NEXORIA (page entière ou fin de la dernière page) : ce n'est
                    # pas du texte du devoir. On garde ce qui le précède, sans détection de tableaux
                    # (les logos et le QR code créent de faux tableaux).
                    avant = plain[:m.start()]
                    if avant.strip():
                        page_texts.append(avant.split("\n"))
                    continue
                page_texts.append(_page_lines_with_tables(pg))
    except Exception:
        raise ExtractionError("PDF illisible.", 422)

    # Nettoyage page par page : un pied de page peut être coupé en deux lignes par l'extraction.
    page_lines = []
    for pt in page_texts:
        cleaned = []
        for l in pt:
            l = l.strip()
            if not l:
                continue
            if l.startswith(TABLE_SENTINEL):
                cleaned.append(l)
                continue
            l = FOOTER_INLINE_RE.sub("", l)
            l = FIN_DOC_INLINE_RE.sub("", l).strip()
            if l:
                cleaned.append(l)
        page_lines.append(cleaned)
    headers = _running_headers([[x for x in pl if not x.startswith(TABLE_SENTINEL)] for pl in page_lines])
    lines = []
    for pl in page_lines:
        for l in pl:
            if not l.startswith(TABLE_SENTINEL):
                for h in headers:
                    if l.startswith(h + " "):
                        l = l[len(h) + 1:].strip()
                    elif l.endswith(" " + h):
                        l = l[: -len(h) - 1].strip()
                if not l or PAGE_FOOTER_RE.match(l) or FIN_DOC_RE.match(l) or l in headers:
                    continue
            lines.append(l)
    lines = _drop_before_body(lines)
    lines = _drop_toc(lines)
    if not lines:
        raise ExtractionError(
            "Aucun texte trouvé dans ce PDF : c'est probablement une photo ou un scan. "
            "Envoie plutôt le fichier Word (.docx) d'origine.", 422)

    # Les lignes d'un même paragraphe sont recollées ; un titre, un tableau ou une fin de phrase ouvre un nouveau bloc.
    paras, cur = [], ""
    i = 0
    while i < len(lines):
        l = lines[i]
        if l.startswith(TABLE_SENTINEL):
            rows = []
            while i < len(lines) and lines[i].startswith(TABLE_SENTINEL):
                rows.append(lines[i][len(TABLE_SENTINEL):])
                i += 1
            caption = ""
            if cur and TABLE_CAPTION_RE.match(cur):
                caption, cur = cur, ""
            elif paras and TABLE_CAPTION_RE.match(paras[-1]) and "\n" not in paras[-1]:
                caption = paras.pop()
            if cur:
                paras.append(cur)
                cur = ""
            paras.append((caption + "\n" if caption else "") + "\n".join(rows))
            continue
        if std.is_h1(l):
            if cur:
                paras.append(cur)
                cur = ""
            # un titre long est coupé sur plusieurs lignes : « VIII. LA TRANSFORMATION DES PEUPLES »
            # puis « AUTOCHTONES ET LA QUESTION DE » puis « L'IDENTITÉ » appartiennent au même titre
            if ROMAN_NUM_HEAD_RE.match(l):
                while (i + 1 < len(lines) and not lines[i + 1].startswith(TABLE_SENTINEL)
                       and len(lines[i + 1]) <= 70 and lines[i + 1] == lines[i + 1].upper()
                       and re.search(r"[A-ZÀ-Ý]{2}", lines[i + 1])
                       and not ANY_HEAD_START_RE.match(lines[i + 1])
                       and not INTRO_RE.match(lines[i + 1]) and not CONCL_TITLE_RE.match(lines[i + 1])
                       and not lines[i + 1].upper().startswith(("PETITE BIBLIO", "BIBLIOGRAPHIE", "ANNEXE"))):
                    l = l + " " + lines[i + 1]
                    i += 1
            paras.append(l)
            i += 1
            continue
        # deux étiquettes courtes consécutives (légendes d'un schéma, cellules d'une liste) ne forment
        # pas une phrase : on ne les recolle pas
        etiquette = (cur and len(cur) <= 60 and len(l) <= 60 and l[:1].isupper()
                     and not cur.endswith(END_PUNCT))
        if cur and not cur.endswith(END_PUNCT) and not etiquette:
            cur = cur + " " + l
        else:
            if cur:
                paras.append(cur)
            cur = l
        i += 1
    if cur:
        paras.append(cur)
    return "\n\n".join(_listes_d_etiquettes(paras))


def _is_nexoria_pdf(data):
    """Un PDF dont le producteur est NEXORIA : un document déjà mis en page, à réinjecter avec prudence."""
    import pdfplumber
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            return "NEXORIA" in str((pdf.metadata or {}).get("Producer", "")).upper()
    except Exception:
        return False


def extract_document(filename, data):
    if not data:
        raise ExtractionError("Fichier vide.", 422)
    if len(data) > MAX_BYTES:
        raise ExtractionError("Fichier trop volumineux (15 Mo maximum).", 413)

    name = (filename or "").lower()
    if name.endswith(".docx"):
        text, suspects = docx_to_text(data)
    elif name.endswith(".pdf"):
        text, suspects = pdf_to_text(data), []
    else:
        raise ExtractionError("Format non pris en charge : .docx ou .pdf uniquement.", 415)

    rec = nexoria_structure.reconstruire(nettoyer(text))
    paras = paragraphs_from_markdown(rec["texte"])
    if not paras:
        raise ExtractionError("Aucun texte trouvé dans le document.", 422)

    titres = [p for p in paras if std.is_h1(p)]
    result = {
        "corps_texte": "\n\n".join(paras),
        "titres": titres,
        "titres_non_reconnus": suspects,
        "nb_paragraphes": len(paras),
        "nb_caracteres": sum(len(p) for p in paras),
    }
    result["diagnostic"] = rec["avis"] + diagnostics(paras, result["nb_caracteres"])
    result["titres_deduits"] = rec["deduits"]
    if name.endswith(".pdf") and _is_nexoria_pdf(data):
        result["avertissement"] = (
            "Ce PDF a été produit par NEXORIA. Les lettrines (première lettre des paragraphes) "
            "et certaines lettres peuvent être mal relues à l'extraction. Pour un résultat fiable, "
            "envoie le fichier Word (.docx) d'origine.")
    return result
