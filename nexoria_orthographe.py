# -*- coding: utf-8 -*-
"""NEXORIA v3.20 — signalement des fautes d'orthographe probables.

Le module ne corrige RIEN : il liste les mots absents du dictionnaire français, avec une suggestion,
pour qu'une personne valide avant remise. Un devoir qui n'a aucun mot suspect passe sans relecture
orthographique ; un devoir qui en a est classé « À vérifier ».

Ce qui est ignoré (pour limiter les faux signalements) : noms propres (mot capitalisé), chiffres
romains, sigles en majuscules, mots de moins de 3 lettres, mots du lexique maison
(data/lexique_nexoria.txt, à enrichir au fil des documents) et mots composés dont chaque partie est connue.
Si la bibliothèque pyspellchecker n'est pas installée, le module se désactive sans erreur.
"""
import os
import re

_DIR = os.path.dirname(os.path.abspath(__file__))
_SP = {"obj": None, "tente": False}
MAX_SIGNALES = 40

MOT_RE = re.compile(r"[A-Za-zÀ-ÿŒœÆæ]+(?:[-’'][A-Za-zÀ-ÿŒœÆæ]+)*")
ROMAIN_RE = re.compile(r"^(?=[ivxlcdm]+$)m{0,3}(cm|cd|d?c{0,3})(xc|xl|l?x{0,3})(ix|iv|v?i{0,3})(e|er|re|ème)?$", re.I)
# élisions que l'on découpe : l'héritage → héritage ; mais aujourd'hui reste entier
ELISION_RE = re.compile(r"^(?:[ldjmtsnc]|qu|jusqu|lorsqu|puisqu|quoiqu)['’]", re.I)


def _charger():
    if _SP["tente"]:
        return _SP["obj"]
    _SP["tente"] = True
    try:
        from spellchecker import SpellChecker
        sp = SpellChecker(language="fr")
        chemin = os.path.join(_DIR, "data", "lexique_nexoria.txt")
        if os.path.exists(chemin):
            mots = [l.strip().lower() for l in open(chemin, encoding="utf-8")
                    if l.strip() and not l.startswith("#")]
            sp.word_frequency.load_words(mots)
        _SP["obj"] = sp
    except Exception:
        _SP["obj"] = None
    return _SP["obj"]


def _connu(sp, mot):
    m = mot.lower().replace("’", "'")
    if m in ("aujourd'hui",):
        return True
    if not sp.unknown([m]):
        return True
    # mots composés : chaque partie doit être connue
    parts = [p for p in re.split(r"[-]", m) if p]
    if len(parts) > 1 and all((len(p) <= 2 or not sp.unknown([p])) for p in parts):
        return True
    return False


def signaler(texte):
    """Retourne None si le correcteur est indisponible, sinon une liste [(mot, suggestion)]."""
    sp = _charger()
    if sp is None:
        return None
    vus, sortie = set(), []
    texte = re.sub(r"(?:https?://|www\.)\S+", " ", texte or "")   # adresses web : pas de l'orthographe
    for ligne in texte.split("\n"):
        ligne = ligne.replace(" ", " ")
        for m in MOT_RE.finditer(ligne):
            mot = m.group(0)
            mot = ELISION_RE.sub("", mot)
            mot = mot.replace("’", "'")
            if "'" in mot and mot.lower() != "aujourd'hui":
                morceaux = [x for x in mot.split("'") if x]
            else:
                morceaux = [mot]
            debut_phrase = (m.start() == 0) or bool(re.search(r"[.!?:»]\s*$", ligne[:m.start()]))
            for w in morceaux:
                if len(w) < 3 or sum(1 for ch in w if ch.isupper()) >= 2 or ROMAIN_RE.match(w):
                    continue
                if w[0].isupper() and not debut_phrase:
                    continue  # nom propre probable
                if _connu(sp, w):
                    continue
                cle = w.lower()
                if cle in vus:
                    continue
                vus.add(cle)
                sug = None
                try:
                    sug = sp.correction(cle)
                except Exception:
                    pass
                sortie.append((w, sug if sug and sug != cle else None))
    return sortie[:MAX_SIGNALES]
