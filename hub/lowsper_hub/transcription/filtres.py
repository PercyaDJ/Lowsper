"""Filtres du texte transcrit, repris de app/js/transcript.js : inventions de Whisper et répétitions."""

import unicodedata

import regex

_INVENTIONS = [
    regex.compile(s)
    for s in (
        r"sous[- ]?titr\w* (realise|fait|par)",
        r"amara\.?org",
        r"sous[- ]?titrage (st|societe|radio)",
        r"merci d'avoir regarde",
        r"abonnez[- ]vous",
        r"n'oubliez pas de (vous abonner|liker|like)",
        r"thanks? (you )?for watching",
        r"please subscribe",
        r"subtitles? by",
        r"^(\.|,|!|\?|…|\s)*$",
        r"^(musique|music|applaudissements|rires|silence)$",
        r"^(?:(?:euh|heu|hum|hmm|mmh?|bah|ben|ah|oh)[\s.,!?…]*)+$",
    )
]
_SEULE = regex.compile(r"^(merci|thank you|bye|au revoir)\.?$")


def _normal(t: str) -> str:
    t = "".join(c for c in unicodedata.normalize("NFD", t.lower()) if not "\u0300" <= c <= "\u036f")
    return " ".join(regex.sub(r"[\[\]()*]", " ", t.replace("’", "'").replace("`", "'")).split())


def est_une_invention(texte: str, duree: float) -> bool:
    n = _normal(texte)
    return not n or any(m.search(n) for m in _INVENTIONS) or (duree < 1.2 and bool(_SEULE.match(n)))


def sans_repetition(texte: str) -> str:
    """Groupe de mots dit trois fois de suite ou plus, ou deux fois s'il fait six mots : gardé une fois."""
    mots = texte.split()
    cles = [regex.sub(r"[^\p{L}\p{N}']", "", _normal(m)) for m in mots]
    sortie: list[str] = []
    i = 0
    while i < len(mots):
        saut = 0
        for n in range(1, min(20, (len(mots) - i) // 2) + 1):
            fois = 1
            while cles[i + fois * n : i + (fois + 1) * n] == cles[i : i + n] and any(cles[i : i + n]):
                fois += 1
            if fois >= 3 or (fois == 2 and n >= 6):
                # Le dernier exemplaire est gardé : il porte la ponctuation de la suite
                saut = (fois - 1) * n
                break
        i += saut
        sortie.append(mots[i])
        if saut:
            sortie += mots[i + 1 : i + n]
            i += n - 1
        i += 1
    return " ".join(sortie)
