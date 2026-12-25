"""The generic trade words of construction schedules, French and English, read as one.

A planner asks in French or in English; the schedule is mostly in English. Generic words only: a company's
own words and the names of its projects stay in the folder XERSCOPE_LEXICON names (``lexicon``, ADR-0021).
"""

from __future__ import annotations

from .lexicon import Lexicon, lexicon_from_groups

GROUPS = [
    ["mise en service", "commissioning"],
    ["essais", "essai", "tests", "test", "testing"],
    ["électricité", "électrique", "electrical"],
    ["mécanique", "mechanical"],
    ["plomberie", "plumbing"],
    ["génie civil", "civil", "civil works"],
    ["terrassement", "earthworks", "excavation"],
    ["fondations", "foundations"],
    ["dalle", "slab"],
    ["béton", "concrete"],
    ["charpente métallique", "structural steel", "steelwork"],
    ["toiture", "couverture", "roofing", "roof"],
    ["façade", "facade", "cladding"],
    ["cloisons", "partitions"],
    ["peinture", "painting"],
    ["tuyauterie", "piping", "pipework"],
    ["câblage", "cabling", "cable"],
    ["chemin de câbles", "cable tray"],
    ["groupe électrogène", "generator"],
    ["onduleur", "ups"],
    ["transformateur", "transformer"],
    ["refroidissement", "cooling"],
    ["incendie", "fire"],
    ["sécurité", "security"],
    ["études", "ingénierie", "conception", "engineering", "design"],
    ["achats", "approvisionnement", "procurement"],
    ["livraison", "delivery"],
    ["fabrication", "manufacturing"],
    ["pose", "montage", "installation"],
    ["démolition", "demolition"],
    ["permis", "permit"],
    ["réception", "handover"],
    ["réserves", "snagging", "punch list"],
    ["formation", "training"],
    ["aménagements extérieurs", "external works", "landscaping"],
    ["salle", "hall", "room"],
    ["étage", "niveau", "floor", "level"],
    ["bâtiment", "building"],
]
GLOSSARY: Lexicon = lexicon_from_groups(GROUPS)
