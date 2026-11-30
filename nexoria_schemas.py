# -*- coding: utf-8 -*-
"""
NEXORIA v3.17 — schémas automatiques
=====================================
Repère dans le texte brut les énumérations et les transforme en schéma ou en tableau :

  flow  : étapes successives, dessinées en colonne numérotée avec flèches
          - « Étape 1 : … », « Phase 2 … » (au moins 3 de suite)
          - « Premièrement… Ensuite… Enfin… » (au moins 3 de suite)
          - « 1. … » sous une phrase qui finit par « : »
          - « A → B → C » sur une seule ligne
  tree  : un élément racine suivi de 3 ou 4 sous-éléments courts (puces sous une phrase « … : »)
  table : au moins 3 lignes « Terme : définition » sous une phrase « … : »

Règles de prudence : rien n'est transformé sans motif net ; le texte reste inchangé sinon.
Les blocs déjà explicites (« Tableau N — … », « Schéma conseillé… ») sont traités avant, par nexoria_tables.
"""
import math
import re

from reportlab.lib import colors
from reportlab.platypus import Flowable, KeepTogether, Spacer

import nexoria_polices as P
from nexoria_tables import _wrap

BLACK = colors.HexColor("#1C1C1C")
GREY = colors.HexColor("#666666")

STEP_MARK = re.compile(r"^(?:[ÉE]tape|Phase)\s+(\d{1,2}|[IVX]{1,4})\s*[:.\-—–]?\s*(.*)$", re.I)
ORDINAL = re.compile(r"^(\d{1,2})[.)]\s+(.+)$")
SEQ_WORD = re.compile(r"^(Premi[èe]rement|Deuxi[èe]mement|Troisi[èe]mement|Quatri[èe]mement|"
                      r"D'abord|Tout d'abord|Ensuite|Puis|Enfin|Finalement)\b[,:]?\s*(.*)$", re.I)
BULLET = re.compile(r"^(?:[-•*–]|•)\s+(.+)$")
KV = re.compile(r"^([^:]{2,40}?)\s*:\s+(\S.{2,})$")
ARROWS = re.compile(r"\s*(?:→|->|⇒)\s*")


def _step_text(q):
    """Texte d'une étape : sans l'étiquette « Étape n : » ni le numéro « 1. »."""
    m = STEP_MARK.match(q)
    if m:
        return (m.group(2) or q).strip()
    m = ORDINAL.match(q)
    if m:
        return m.group(2).strip()
    return q.strip()


def _is_step(q, lead):
    if len(q) > 160:
        return False
    if STEP_MARK.match(q) or SEQ_WORD.match(q):
        return True
    return bool(lead) and bool(ORDINAL.match(q))


def _run_steps(items, i, lead):
    """Étapes consécutives à partir de i (au moins 3), sinon None."""
    j, steps = i, []
    while j < len(items) and isinstance(items[j], str) and _is_step(items[j], lead):
        steps.append(_step_text(items[j]))
        j += 1
    return (steps, j) if len(steps) >= 3 else (None, i)


PLACEHOLDER_RE = re.compile(r"^\[\s*SCH[ÉE]MA\s*\d*\s*:\s*(.+?)\s*\]$", re.I)
HIERARCHIE_RE = re.compile(r"organisation|architecture|mod[èe]le|gouvernance|pilotage|structure", re.I)


def _depuis_marqueur(contenu):
    """« Titre — a, b et c » issu d'un marqueur [SCHÉMA n : …] -> flow ou tree ; None si rien de net."""
    parts = re.split(r"\s[—–-]\s", contenu, maxsplit=1)
    titre = parts[0].strip()
    if len(parts) < 2:
        return None
    items = [x.strip() for x in re.split(r"\s*,\s*|\s+et\s+", parts[1]) if x.strip()]
    if not (2 <= len(items) <= 6) or any(len(x.split()) > 5 for x in items):
        return None  # phrase trop longue pour être une étape : on ne l'invente pas
    if HIERARCHIE_RE.search(titre) and len(items) <= 4:
        return {"special": "tree", "title": None, "root": titre, "children": items}
    if len(items) >= 3:
        return {"special": "flow", "title": titre, "steps": items}
    return None


def _entetes(titre, paires=None):
    """En-têtes du tableau « Terme : définition ».

    Priorité au titre de la section ; sinon au contenu : des libellés courts
    (1 à 3 mots) suivis de définitions développées donnent « Terme / Définition ».
    """
    t = (titre or "").lower()
    if re.search(r"crit[èe]re|indicateur|[ée]valuation|crit[èe]res", t):
        return ["Critère", "Précision"]
    if re.search(r"terme|notion|d[ée]finition|glossaire|vocabulaire", t):
        return ["Terme", "Définition"]
    if paires:
        cles = [len(k.split()) for k, _ in paires]
        vals = [len(v.split()) for _, v in paires]
        if max(cles) <= 3 and sum(vals) / len(vals) >= 5:
            return ["Terme", "Définition"]
    return ["Élément", "Précision"]


def detect(items):
    """Transforme les paragraphes détectés en blocs {"special": flow|tree|table, ...}."""
    out, i, n = [], 0, len(items)
    while i < n:
        p = items[i]
        if not isinstance(p, str):
            out.append(p)
            i += 1
            continue
        # 1. A → B → C (éventuellement précédée d'une phrase « … : »)
        ttl, chain = None, p
        if ":" in p and ARROWS.search(p.rsplit(":", 1)[1]):
            ttl, chain = p.rsplit(":", 1)[0].strip(), p.rsplit(":", 1)[1]
        if ARROWS.search(chain) and (ttl or not chain.rstrip().endswith(".")):
            parts = [x.strip() for x in ARROWS.split(chain) if x.strip()]
            parts[-1] = parts[-1].rstrip(".").strip()
            if 3 <= len(parts) <= 6 and all(len(x) <= 60 for x in parts):
                out.append({"special": "flow", "title": ttl, "steps": parts, "badges": False})
                i += 1
                continue
        mk = PLACEHOLDER_RE.match(p)
        if mk:
            bloc = _depuis_marqueur(mk.group(1))
            if bloc:
                out.append(bloc)
            else:
                out.append("Schéma : " + mk.group(1))  # pas de liste nette : le texte reste, sans crochets
            i += 1
            continue
        lead = p.rstrip().endswith(":") and len(p) <= 110
        title = p.rstrip(" :").strip() if lead else None
        if lead:
            # 2. étapes numérotées ou nommées après une phrase « … : »
            steps, j = _run_steps(items, i + 1, lead)
            if steps:
                out.append({"special": "flow", "title": title, "steps": steps})
                i = j
                continue
            # 3a. lignes « Terme : définition » directement sous la phrase : tableau
            j, kvs = i + 1, []
            while j < n and isinstance(items[j], str) and KV.match(items[j]) and len(items[j]) <= 160:
                kvs.append(KV.match(items[j]))
                j += 1
            if len(kvs) >= 3:
                rows = [_entetes(title, [(m.group(1).strip(), m.group(2).strip()) for m in kvs])] + [[m.group(1).strip(), m.group(2).strip()] for m in kvs]
                out.append({"special": "table", "caption": title, "rows": rows})
                i = j
                continue
            # 3. puces : arborescence (3 ou 4) ou tableau de « Terme : définition » (3 ou plus)
            j, bl = i + 1, []
            while j < n and isinstance(items[j], str) and BULLET.match(items[j]):
                bl.append(BULLET.match(items[j]).group(1).strip())
                j += 1
            kv = [KV.match(x) for x in bl]
            if len(bl) >= 3 and all(kv):
                rows = [_entetes(title, [(m.group(1).strip(), m.group(2).strip()) for m in kv])] + [[m.group(1).strip(), m.group(2).strip()] for m in kv]
                out.append({"special": "table", "caption": title, "rows": rows})
                i = j
                continue
            if 3 <= len(bl) <= 4 and all(len(x) <= 70 for x in bl):
                out.append({"special": "tree", "title": None, "root": title, "children": bl})
                i = j
                continue
        # 4. étapes sans phrase d'introduction
        steps, j = _run_steps(items, i, None)
        if steps:
            out.append({"special": "flow", "title": None, "steps": steps})
            i = j
            continue
        out.append(p)
        i += 1
    return out


# ------------------------------------------------------------------------------------
# Dessin
# ------------------------------------------------------------------------------------
def _box(c, x, y, w, h, text, line_color, text_color, size=9.5):
    c.setStrokeColor(line_color)
    c.setLineWidth(0.9)
    c.setFillColor(colors.white)
    c.roundRect(x, y, w, h, 5, stroke=1, fill=1)
    c.setFillColor(text_color)
    font = P.F["sans"]
    c.setFont(font, size)
    lines = _wrap(text, font, size, w - 16)[:3]
    lh = size + 3
    ty = y + h / 2 + (len(lines) - 1) * lh / 2 - size * 0.35
    for ln in lines:
        c.drawCentredString(x + w / 2, ty, ln)
        ty -= lh


def _arrow_down(c, x, y_from, y_to, line_color):
    c.setStrokeColor(line_color)
    c.setFillColor(line_color)
    c.setLineWidth(1)
    c.line(x, y_from, x, y_to + 6)
    p = c.beginPath()
    p.moveTo(x, y_to)
    p.lineTo(x - 4, y_to + 7)
    p.lineTo(x + 4, y_to + 7)
    p.close()
    c.drawPath(p, stroke=0, fill=1)


class FlowChart(Flowable):
    """Étapes en colonne : pastille numérotée à gauche, texte dans un cadre, flèches entre les étapes."""

    def __init__(self, steps, title, line_color, cap_color, text_color, badges=True):
        Flowable.__init__(self)
        self.steps, self.title, self.badges = steps, title, badges
        self.line_color, self.cap_color, self.text_color = line_color, cap_color, text_color
        self.box_h, self.gap = 38, 22

    def wrap(self, aw, ah):
        self.aw = aw
        self.box_w = min(aw * 0.62, 320)
        cap = 22 if self.title else 4
        self.total_h = cap + len(self.steps) * self.box_h + (len(self.steps) - 1) * self.gap
        return (aw, self.total_h)

    def draw(self):
        c, cx = self.canv, self.aw / 2
        y = self.total_h
        if self.title:
            c.setFont(P.F["sans_i"], 9.5)
            c.setFillColor(self.cap_color)
            c.drawCentredString(cx, y - 12, self.title)
            y -= 22
        else:
            y -= 4
        bx = cx - self.box_w / 2 + (14 if self.badges else 0)
        for k, text in enumerate(self.steps):
            top = y - self.box_h
            # pastille numérotée
            if self.badges:
                c.setFillColor(self.line_color)
                c.circle(bx - 20, top + self.box_h / 2, 10, stroke=0, fill=1)
                c.setFillColor(colors.white)
                c.setFont(P.F["sans_b"], 9)
                c.drawCentredString(bx - 20, top + self.box_h / 2 - 3.2, str(k + 1))
            _box(c, bx, top, self.box_w, self.box_h, text, self.line_color, self.text_color)
            if k < len(self.steps) - 1:
                _arrow_down(c, bx + self.box_w / 2, top, top - self.gap, self.line_color)
            y = top - self.gap


class TreeChart(Flowable):
    """Racine en haut, sous-éléments en ligne reliés par une barre horizontale."""

    def __init__(self, root, children, line_color, cap_color, text_color):
        Flowable.__init__(self)
        self.root, self.children = root, children
        self.line_color, self.cap_color, self.text_color = line_color, cap_color, text_color
        self.root_h, self.child_h, self.bus = 32, 46, 24

    def wrap(self, aw, ah):
        self.aw = aw
        self.root_w = min(260, aw * 0.6)
        self.total_h = (self.root_h if self.root else 0) + self.bus + 14 + self.child_h + 4
        return (aw, self.total_h)

    def draw(self):
        c, cx, n = self.canv, self.aw / 2, len(self.children)
        y = self.total_h
        if self.root:
            _box(c, cx - self.root_w / 2, y - self.root_h, self.root_w, self.root_h,
                 self.root, self.line_color, self.text_color, size=10)
            y -= self.root_h
        bus_y = y - self.bus
        if self.root:
            _arrow_down(c, cx, y, bus_y + 0.5, self.line_color)  # racine -> barre
        gap = 12
        child_w = min(150, (self.aw - gap * (n - 1)) / n)
        x0 = cx - (child_w * n + gap * (n - 1)) / 2
        centers = [x0 + k * (child_w + gap) + child_w / 2 for k in range(n)]
        c.setStrokeColor(self.line_color)
        c.setLineWidth(1)
        c.line(centers[0], bus_y, centers[-1], bus_y)
        child_top = bus_y - 14
        for k, label in enumerate(self.children):
            x = centers[k] - child_w / 2
            c.line(centers[k], bus_y, centers[k], child_top)
            _box(c, x, child_top - self.child_h, child_w, self.child_h, label,
                 self.line_color, self.text_color)


def schema_flowables(d, fw, line_color=None, cap_color=None, text_color=None):
    """Flowables reportlab pour un bloc flow ou tree (style sobre par défaut, couleurs du pack sinon)."""
    lc = line_color or BLACK
    cc = cap_color or GREY
    tc = text_color or BLACK
    if d["special"] == "flow":
        obj = FlowChart(d["steps"], d.get("title"), lc, cc, tc, badges=d.get("badges", True))
    else:
        obj = TreeChart(d.get("root"), d["children"], lc, cc, tc)
    return [KeepTogether([obj]), Spacer(1, 12)]
