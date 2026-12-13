# NEXORIA v3.27

- Plus aucun blocage : le PDF est toujours remis. Les corrections appliquées sont indiquées dans le panneau.
- Correction automatique (core.produire) : polices intégrées, page finale isolée retirée, lettrine remplacée si besoin,
  police de repli si le caractère œ manque (Italiana -> EB Garamond).
- Césure française (pyphen, fr_FR) : la justification ne laisse presque plus de grands espaces (150 -> 42 lignes sur le test).
- Normalisation typographique automatique (nexoria_typo.py) : espaces multiples, élisions cassées (« L 'Amérique » -> « L’Amérique »),
  caractères invisibles. Les mots du texte ne sont jamais modifiés.
- Contrôle d'intégrité : une coupure de mot par la césure est recollée avant comparaison.
- Panneau v6 : affiche les corrections et les points à relire ; bouton « Forcer » supprimé.

Fichiers : app.py, core.py, nexoria_gate.py, nexoria_typo.py (nouveau), nexoria_integrite.py,
nexoria_engine_standard.py, nexoria_engine_excellence.py, nexoria_polices.py, panneau_generation.html, requirements.txt.
Dépendance ajoutée : pyphen==0.19.0.
