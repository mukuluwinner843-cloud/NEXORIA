# -*- coding: utf-8 -*-
"""
NEXORIA — mise en forme typographique intelligente (v3.17-pro)
==============================================================
Normalise le texte AVANT structure et moteur, sans réécrire le fond.

Objectif : zéro coquille de surface sur des lots (centaines de devoirs) :
  - élisions et apostrophes (L'Amérique, pas L 'Amérique ni L a …)
  - majuscule de début de paragraphe
  - guillemets français
  - espaces insécables avant : ; ! ? %
  - espaces multiples, lignes vides excessives
  - artefacts de collage (L a, D un, Àl'horizon, etc.)

API :
  normaliser(texte) -> (texte_propre, journal)
  journal = liste de chaînes décrivant les corrections (pour logs batch)
"""
from __future__ import annotations

import re
import unicodedata
from typing import List, Tuple

NBSP = "\u00a0"
JOURNAL_MAX = 40  # ne pas noyer les logs


def _norm_apostrophes(t: str) -> str:
    # Apostrophes : toutes ramenées à l'apostrophe typographique ’ (v3.28)
    return t.replace("\u2018", "\u2019").replace("`", "\u2019").replace("´", "\u2019").replace("'", "\u2019")


def _fix_elisions(t: str, journal: List[str]) -> str:
    """Corrige les élisions cassées : L 'Amérique, L' Amérique, L a colonisation, etc."""
    before = t

    # L 'X / L' X / L ' X → L'X  (idem D', C', N', S', M', T', J', Qu')
    t = re.sub(
        r"\b([LcdnmstjLCDNMSTJ])\s*['']\s*",
        r"\1'",
        t,
    )
    t = re.sub(
        r"\b(Qu|QU|qu)\s*'\s+",
        lambda m: m.group(1)[0].upper() + m.group(1)[1:].lower() + "'"
        if m.group(1)[0].isupper()
        else "qu'",
        t,
    )

    # L a / L e / L une → La / Le / L'une (mot suivant en minuscules ou majuscule de phrase)
    # Cas fréquent après mauvaise découpe de lettrine ou OCR
    def _l_space_word(m):
        letter, rest = m.group(1), m.group(2)
        # "L a colonisation" → "La colonisation"
        if rest.lower() in ("a", "e", "es", "on", "ui", "ors"):
            return letter + rest.lower()
        return m.group(0)

    t = re.sub(r"\b([LD])\s+(a|e|es|on|ui|ors)\b", _l_space_word, t, flags=re.I)

    # D un / D une → D'un / D'une
    t = re.sub(r"\b([Dd])\s+(un|une|une)\b", r"\1'\2", t)
    t = re.sub(r"\b([Dd])\s+(abord|ailleurs|après|autant)\b", r"\1'\2", t, flags=re.I)

    # C est → C'est
    t = re.sub(r"\b([Cc])\s+est\b", r"\1'est", t)
    t = re.sub(r"\b([Nn])\s+est\b", r"\1'est", t)

    # Àl'horizon / Al'horizon / àl' → À l' / à l'
    t = re.sub(r"\bÀl['']", "À l'", t)
    t = re.sub(r"\bàl['']", "à l'", t)
    t = re.sub(r"\bAl[''](?=[a-zàâäéèêëïîôùûüœ])", "À l'", t)

    # Espace parasite après apostrophe d'élision déjà correcte : L' Institut → L'Institut
    t = re.sub(r"([LcdnmstjLCDNMSTJ]')\s+", r"\1", t)
    t = re.sub(r"(qu'|Qu'|QU')\s+", lambda m: m.group(1).replace("QU'", "Qu'"), t)

    if t != before:
        journal.append("élisions / apostrophes normalisées")
    return t


def _fix_guillemets(t: str, journal: List[str]) -> str:
    before = t
    t = t.replace("<<<", "«").replace(">>>", "»")
    t = t.replace("<<", "«").replace(">>", "»")
    t = t.replace("``", "«").replace("''", "»")
    # Espaces insécables françaises à l'intérieur des guillemets : « mot » (jamais de coupure après « ou avant »)
    t = re.sub(r"«[ \t\u00a0]*", "«" + NBSP, t)
    t = re.sub(r"[ \t\u00a0]*»", NBSP + "»", t)
    t = re.sub(r"«\u00a0»", "«" + NBSP + "»", t)

    opens = t.count("«")
    closes = t.count("»")
    if opens > closes:
        t = t + ((NBSP + "»") * (opens - closes))
        journal.append("guillemets fermants ajoutés")
    if t != before and "guillemets" not in " ".join(journal):
        journal.append("guillemets normalisés")
    return t


def _fix_nbsp(t: str, journal: List[str]) -> str:
    before = t
    # Espace insécable avant ponctuation haute
    t = re.sub(r" +([;:!?])", NBSP + r"\1", t)
    # v3.28 : « demander: » -> « demander : » (espace fine insécable avant ; : ! ? après un mot)
    t = re.sub(r"(?<=[^\W\d_])([;:!?])(?=\s|$)", NBSP + r"\1", t)
    # Virgule : pas d'espace avant (« 2030 , soit » -> « 2030, soit »)
    t = re.sub(r"(?<=\S) +,(?=\s|\S|$)", ",", t)
    # Point : pas d'espace après un mot (« l'eau . » -> « l'eau. »), sans toucher aux nombres ni aux points de suspension
    t = re.sub(r"(?<=[^\W_]) +\.(?=\s|$)", ".", t)  # mots et années (« 2026 . ») ; pas de point décimal détaché
    # Pourcentage
    t = re.sub(r"(\d)\s*%", r"\1" + NBSP + "%", t)
    # Guillemets déjà gérés ; éviter double espaces
    if t != before:
        journal.append("espaces insécables")
    return t


def _fix_spaces_and_lines(t: str, journal: List[str]) -> str:
    before = t
    t = t.replace("\r\n", "\n").replace("\r", "\n")
    t = re.sub(r"[ \t]+", " ", t)
    t = re.sub(r" *\n *", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    # Espaces en début/fin de ligne
    t = "\n".join(line.strip() for line in t.split("\n"))
    t = t.strip()
    if t != before:
        journal.append("espaces / lignes compactés")
    return t


def _fix_paragraph_capitals(t: str, journal: List[str]) -> str:
    """Majuscule en début de chaque paragraphe (après ligne vide ou début de texte)."""
    parts = re.split(r"(\n\n+)", t)
    changed = False
    out = []
    for i, part in enumerate(parts):
        if not part or part.startswith("\n"):
            out.append(part)
            continue
        # Ne pas toucher aux titres tout en capitales ou aux listes
        first_line = part.split("\n", 1)[0].strip()
        if first_line.isupper() and len(first_line) > 2:
            out.append(part)
            continue
        if re.match(r"^([IVXLC]{1,5}|\d{1,2})[.)]\s", first_line):
            out.append(part)
            continue
        if part[:1].islower():
            part = part[:1].upper() + part[1:]
            changed = True
        out.append(part)
    if changed:
        journal.append("majuscules de début de paragraphe")
    return "".join(out)


def _fix_common_ocr_glue(t: str, journal: List[str]) -> str:
    """Collages fréquents type OCR / export PDF."""
    before = t
    # I I est → Il est (lettrine doublée résiduelle dans le texte source)
    t = re.sub(r"\bI I\s+", "Il ", t)
    t = re.sub(r"\bL L\s+", "Ll ", t)  # rare
    # Mot collé après chiffre : 22% déjà géré ; 3ème → inchangé
    if t != before:
        journal.append("artefacts OCR / lettrine doublée")
    return t


def _unicode_clean(t: str) -> str:
    # NFC pour stabilité
    t = unicodedata.normalize("NFC", t)
    # Tirets
    t = t.replace("\u2013", "–").replace("\u2014", "—")
    # Points de suspension
    t = t.replace("...", "…")
    return t


# Artefacts de découpage (PDF, drop caps, lignes coupées) : restauration conservatrice.
# Règle de conception : on ne restaure que ce qui est une erreur de découpage certaine, jamais une
# correction de rédaction. Une apostrophe ou une lettre isolée en tête de paragraphe ne peut venir que
# d'un article ou d'une préposition élidé(e) (l' / en) dont la lettre initiale a été perdue.
ARTEFACTS_PARAGRAPHE = {
    # lettre isolée + mot connu en début de paragraphe
    "n définitive": "En définitive",
    "n effet": "En effet",
    "n outre": "En outre",
    "n revanche": "En revanche",
    "n somme": "En somme",
    "n conclusion": "En conclusion",
}


def _restaurer_artefacts(t: str, journal: List[str]) -> str:
    before = t
    lignes = []
    for ligne in t.split("\n"):
        l = ligne.lstrip()
        # apostrophe de tête suivie d'une lettre : « 'Amérique » -> « L'Amérique » (l'article a perdu sa lettre)
        m = re.match(r"^['’]([A-Za-zÀ-ÿ])", l)
        if m:
            l = "L'" + l[1:]
        else:
            for cle, bon in ARTEFACTS_PARAGRAPHE.items():
                if re.match(r"^" + re.escape(cle) + r"(?=[\s,.;:!?]|$)", l, re.I):
                    l = bon + l[len(cle):]
                    break
        lignes.append(l if ligne.strip() else ligne)
    t = "\n".join(lignes)
    if t != before:
        journal.append("artefacts de découpage restaurés")
    return t



def normaliser(texte: str) -> Tuple[str, List[str]]:
    """
    Point d'entrée unique appelé par core.build_pdf.

    Returns
    -------
    texte_propre : str
    journal : list[str]
        Résumé des familles de corrections appliquées (pas chaque occurrence).
    """
    if not texte or not str(texte).strip():
        return texte or "", ["texte vide"]

    journal: List[str] = []
    t = str(texte)

    t = _unicode_clean(t)
    t = _restaurer_artefacts(t, journal)
    t = _norm_apostrophes(t)
    t = _fix_spaces_and_lines(t, journal)
    t = _fix_elisions(t, journal)
    t = _fix_guillemets(t, journal)
    t = _fix_nbsp(t, journal)
    t = _fix_common_ocr_glue(t, journal)
    t = _fix_paragraph_capitals(t, journal)
    # Second passage espaces (après insertions)
    t = re.sub(r"[ \t]{2,}", " ", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    t = t.strip()

    if not journal:
        journal.append("aucune correction typo nécessaire")

    return t, journal[:JOURNAL_MAX]


def audit_typo(texte: str) -> List[str]:
    """Détecte des coquilles restantes sans modifier le texte (pour logs batch)."""
    issues = []
    if re.search(r"\b[Lcdnmstj]\s+'", texte):
        issues.append("espace avant apostrophe d'élision")
    if re.search(r"\bÀl['']|\bAl[''][a-z]", texte):
        issues.append("Àl' / Al' sans espace")
    if "<<" in texte or ">>" in texte:
        issues.append("guillemets bruts << >>")
    if re.search(r"\bI I\s", texte):
        issues.append("lettrine doublée I I")
    if re.search(r"[a-zàâäéèêë] {2,}[a-z]", texte):
        issues.append("espaces doubles dans un mot")
    return issues
