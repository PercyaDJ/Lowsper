"""Compte rendu extractif : portage de app/js/extract.js (decision.md §40), à l'identique.

Rien n'est réécrit : chaque phrase retenue est une sous-chaîne exacte d'une réplique. Un test de
parité compare ce module à la version JavaScript sur tous les corpus du dépôt : toute correction se
fait des deux côtés, ou pas du tout. Les règles propres au Hub sont dans enrichir.py.
"""

from collections.abc import Sequence
from dataclasses import dataclass

import regex

# Espaces de JavaScript (\s), qui diffèrent un peu de ceux de Python
_ESPACE = "[\\t\\n\\v\\f\\r \\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff]"
_LETTRE = r"[\p{L}\p{N}]"
# \b qui connaît les lettres accentuées, comme dans extract.js
_LIMITE = f"(?:(?<!{_LETTRE})(?={_LETTRE})|(?<={_LETTRE})(?!{_LETTRE}))"


def _motifs(*sources: str) -> tuple[regex.Pattern[str], ...]:
    return tuple(regex.compile(s.replace(r"\b", _LIMITE)) for s in sources)


def _un(motifs: tuple[regex.Pattern[str], ...], s: str) -> bool:
    return any(m.search(s) for m in motifs)


PAS_MAINTENANT = _motifs(
    r"\bsi (on|nous|j'|je|tu|vous|il|elle|ils|elles)\b.{0,40}\b(avai[st]|avaient|avions|aviez|étai[st]"
    r"|étaient|étions)\b",
    r"\b(pourrai[st]|pourrait|pourrions|pourriez|pourraient|aurai[st]|aurait|aurions|auraient) (pu|dû"
    r"|été|eu)\b",
    r"\b(on|nous|ils|elles|il|elle|ça|cela) (pourrait|pourrions|pourraient|devrait|devrions|faudrait)\b",
    r"\b(en théorie|à une époque|par le passé|autrefois)\b",
    r"\b(avai[st]|avaient|avions|aviez) \p{L}+(é|ée|és|ées|i|is|it|u|us)\b",
    r"\b(je (vous |te )?rappelle qu|pour rappel|comme convenu|comme prévu)\b",
    r"\bif (we|i|you|they|he|she|it|someone) (had|were|did)\b",
    r"\b(we|i|they|it|that|this|he|she) (could|would|might)\b",
    r"\b(had|used to|ago|in the past|in theory|back then|back in|to remind|as agreed|as we agreed"
    r"|as planned)\b",
    r"\b(last year|last time|at the time)\b.{0,60}\b(decided|agreed|chose|was|were|did|tried|looked|went"
    r"|bought|charged)\b",
    r"\b(decided|agreed|chose|was|were|did|tried|looked|went|bought|charged)\b.{0,60}\b(last year"
    r"|last time|at the time)\b",
    r"\bkeep \p{L}+ing\b",
)
PROPOSITION = _motifs(
    r"\bje (propose|suggère)\b",
    r"\b(il faudrait|il faut que(?! je\b| j')|faudrait-il|on devrait|ce serait bien)\b",
    r"\b(i suggest|i propose|we should|someone should|it would be|maybe we)\b",
)
DECISION = _motifs(
    r"\bc'est (décidé|validé|acté|tranché|entendu|réglé|arrêté)\b",
    r"\b(on a|nous avons) (décidé|tranché|validé|retenu|choisi|acté|convenu|arrêté)\b",
    r"\b(on|nous) (la |le |les |l'|y |en )?(retient|retenons|garde|gardons|conserve|conservons|maintient"
    r"|maintenons|valide|validons|choisit|choisissons|prend|prenons|adopte|adoptons|abandonne"
    r"|abandonnons|reporte|reportons|décale|décalons|annule|annulons|arrête|arrêtons|part sur"
    r"|partons sur|opte pour|optons pour|décide|décidons|oublie|oublions|cale|calons|fixe|fixons|passe à"
    r"|passons à|monte|montons|baisse|baissons|limite|limitons|fait passer|faisons passer|supprime"
    r"|supprimons|remplace|remplaçons|repousse|repoussons)\b",
    r"\b(donc|alors|bref|bon|c'est bon|d'accord|très bien|parfait),? (on|nous) (fait|faisons|va|allons"
    r"|prend|prenons|reste|restons|met|mettons) (?!(essayer|voir|commencer|parler)\b)(\p{L}+ )?(\p{L}+)",
    r"\bon va plutôt\b",
    r"\b(on|nous) ne (fait|faisons|fera|ferons|commande|commandons|lance|lançons|prend|prenons|change"
    r"|changeons|signe|signons|garde|gardons|publie|publions|recrute|recrutons|ouvre|ouvrons) (pas|rien"
    r"|plus)\b",
    r"\b(est|sont|sera|seront) (fixée?s?|arrêtée?s?|validée?s?|retenue?s?|actée?s?|maintenue?s?"
    r"|reportée?s?|annulée?s?|décalée?s?) (au|à|le|la|les|pour|jusqu|en|d'ici)\b",
    r"\b(restera|resteront|sera|seront) (fermée?s?|ouverte?s?|suspendue?s?|gelée?s?)\b",
    r"\bva pour\b",
    r"\b(désormais|dorénavant|à partir de maintenant|à partir d'aujourd'hui)\b",
    r"\bpas de dérogation\b",
    r"\bprochaine? (réunion|point|comité|séance|rendez-vous)\b.{0,40}\b(lundi|mardi|mercredi|jeudi"
    r"|vendredi|samedi|dimanche|le \p{L}+|à \p{L}+ heures?)\b",
    r"^(\p{L}+,? ){0,2}plus aucune?\b",
    r"\bon n'(y revient|en (re)?parle) plus\b",
    r"\bpersonne (n'y |n'|ne |y )?(touche|bouge|sort|entre|signe|commande)\b",
    r"\b(nobody|no one) (touches|drives|moves|uses|opens|signs|orders|goes)\b",
    r"\btant pis pour\b",
    r"^(\p{L}+,? ){0,3}d'accord pour (le|la|les|l'|un|une|ce|cette|\d)",
    r"\b(on|nous) (part|partons|reste|restons) (là-dessus|comme ça)\b",
    r"\b(on|nous) ne \p{L}+ que d(u|e|es)\b",
    r"\b(it's|it is|that's) (decided|settled|agreed|final|confirmed)\b",
    r"\b(we|we've|we have) (decided|agreed|settled|chosen|opted)\b",
    r"\blet's (go with|go for|drop|book|keep|cancel|postpone|stick with|use|pick|choose|skip|freeze|ship"
    r"|launch|move the|push the)\b",
    r"\bwe('ll| will)? (keep|cancel|drop|go with|go for|make an offer|choose|pick|postpone|book|approve"
    r"|publish|ship|stick with|freeze|hire|reject)\b",
    r"\bwe (won't|will not|don't|do not) (offer|do|ship|launch|change|sign|buy|order|hire|release"
    r"|publish|open|extend)\b",
    r"\b(from now on|going forward|from today|from next (week|month|monday|tuesday|wednesday|thursday"
    r"|friday))\b",
    r"\b(we're|we are) (dropping|not doing|not deleting|keeping|going with|cancelling|canceling"
    r"|switching|moving|sticking with|not going|postponing|freezing)\b",
    r"\bwe (quarantine|switch|limit|freeze|drop|cancel|keep|move|postpone|stop|start using)\b",
    r"\b(the board|the committee|the team|everyone|we all) (agrees|agree|approves|approve|votes|vote"
    r"|decides|decide) (on|to|that|for)\b",
    r"\b(meeting|call|sync|session|review) (moves|is moved|is moving) to\b",
    r"\b(is|are|will be) (set|fixed|scheduled|confirmed|moved|postponed|cancelled|canceled|frozen) (for"
    r"|to|on|until)\b",
    r"\bwill (close|open|start|end|stay) (at|on|until|closed|open)\b",
    r"\blet's (do|make it|stay|leave|put|split|say (monday|tuesday|wednesday|thursday|friday|saturday|sunday"
    r"|\p{L}+ (o'clock|percent)))\b(?! (a (quick )?(round|check|recap)|it like|see))",
    r"\b(no more|that settles)\b",
    r"\bnext (meeting|sync|call|review|session) (is|on|will)\b",
)
RECAP = _motifs(
    r"\b(pour résumer|en résumé|je résume|je récapitule|récap|pour récapituler|récapitulons"
    r"|je note les actions|les actions sont|relevé de décisions)\b",
    r"\b(to sum up|to recap|recap|to wrap up|wrapping up|in summary|to summarize|action items are"
    r"|the actions are)\b",
)
RECAP_ACTIONS = _motifs(
    r"\b(actions?|action items?)\b",
)
QUAND = _motifs(
    r"\b(aujourd'hui|demain|ce soir|ce matin|cet après-midi|cette semaine|la semaine prochaine"
    r"|semaine prochaine|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|d'ici|avant (le|la|les|de"
    r"|lundi|mardi|mercredi|jeudi|vendredi|fin)|dès|tout de suite|prochaine?|fin du mois"
    r"|après la réunion|tout à l'heure|la semaine d[ue]|en sortant|dans la (journée|matinée|soirée|semaine)"
    r"|today|tomorrow|tonight|this (week|afternoon|morning|evening)|next (week|month"
    r"|monday|tuesday|wednesday|thursday|friday)|monday|tuesday|wednesday|thursday|friday|saturday"
    r"|sunday|by (the|end|next|tomorrow|tonight)|right after|asap)\b",
)
ACTION = _motifs(
    r"\b(je m'en (charge|occupe)|je (m'|me) (charge|occupe) de|je peux m'en (charger|occuper)"
    r"|je prends (ça|le sujet|ce point))\b",
    r"\b(on|nous|mon équipe|l'équipe|notre équipe) s'en (charge|occupe)\b",
    r"\bje vais (m'|me |le |la |les |lui |leur |vous |l')?\p{L}+(er|ir|re)\b",
    r"\b(je|j') ?(l'|le |la |les |lui |leur |vous |te |en |y )?"
    r"(?!(serai|dirai|saurai|aurai|pourrai|voudrai|reparlerai)\b)"
    r"(ir|\p{L}{2,}r)ai\b",
    r"\bje (l'|le |la |les |lui |leur |vous |te |en |y |leur en |vous en )?(envoie|transmets|relance"
    r"|prépare|contacte|appelle|rappelle|préviens|regarde|vérifie|rédige|mets|passe|fais|termine|finis"
    r"|organise|réserve|écris|demande|partage|corrige|reprends|planifie|cale|bloque|transfère|ajoute"
    r"|crée|installe|commande|lance|m'occupe|me charge|teste|chiffre|mets à jour|fixe|signe|contrôle"
    r"|valide)\b(?! (qu|pas\b|plus\b))",
    r"\b(il )?faut que j(e |')(?!(dise|sache|comprenne|avoue|vous dise)\b)(m'|me |le |la |les |lui |leur |vous "
    r"|l'|en |y )?\p{L}+",
    r"\bje m'y (remets|mets|colle|attelle)\b",
    r"\b(laisse|laissez)(-moi| moi) (faire|voir avec|regarder)\b",
    r"\bje l'aurai\b",
    r"\bje (peux|veux bien|m'engage à) (m'|me |le |la |les |lui |leur |vous |l'|en )?(?!(dire|voir"
    r"|comprendre|imaginer|confirmer|répondre)\b)\p{L}+(er|ir|re)\b",
    r"\bje (vois|regarde|m'arrange) avec\b",
    r"\b(tu|vous) (peux|pourrais|pouvez|pourriez) (t'|te |vous |me |m'|lui |leur |les |l'|en "
    r"|y )?(en )?\p{L}+(er|ir|re)\b.*\?",
    r"\b(est|c'est) pour (toi|vous)\b",
    r"\b(i'll|i will|i'm going to|i am going to|i shall) (?!(be honest|see|say|admit|guess"
    r"|be brief))\p{L}+",
    r"\blet me (?!(think|see|be|say|ask you|know|guess|finish|explain|share my))\p{L}+",
    r"\byou're (on|in charge of|handling|doing)\b",
    r"\bi('ve got to| need to| have to| gotta|'m gonna| am gonna) (?!(say|admit|go|run|be honest|ask|think"
    r"|leave)\b)\p{L}+",
    r"\b(?!(that|it|this)\b)\p{L}+('s| is) on me\b",
    r"\b(leave (that|this|it) (with|to) me|i've got (it|this|that)|i'm on that)\b",
    r"\b(leave it with me|i'm on it|i'll take it|i'll take care|i can take (it|that|care))\b",
    r"\bi can (?!(see|hear|say|imagine|tell|understand|confirm|share my|only))\p{L}+",
    r"\b(can|could|would) you (?!(see|hear|repeat|say|tell me what|explain))\p{L}+.*\?",
    r"\byou (send|take|own|handle|ask|call|check|update|write|prepare|contact|follow up|draft|book"
    r"|review|lead|organise|organize|coordinate)\b",
)
CONFIER_FR = _motifs(
    r"\b(tu|vous) (m'|me |lui |leur |les |l'|nous |en |y )?(envoies|envoyez|contactes|contactez|appelles"
    r"|appelez|relances|relancez|prépares|préparez|transmets|transmettez|regardes|regardez|vérifies"
    r"|vérifiez|rédiges|rédigez|fais|faites|prends|prenez|organises|organisez|réserves|réservez|préviens"
    r"|prévenez|passes|passez|mets|mettez|écris|écrivez|demandes|demandez|t'occupes|vous occupez"
    r"|te charges|vous chargez|gères|gérez)\b",
)
# Première personne au présent : une tâche seulement si la phrase dit quand
SOI_FR = _motifs(
    r"\b(je|j') ?((l'|le |la |les |lui |leur |vous |te |t'|en |y |m'|me )*)(?!(ai|avais|aurais|suis|étais|peux"
    r"|pouvais|pense|crois|sais|dis|disais|voulais|voudrais|trouve|espère|ne|n'\p{L}+|vois|comprends|parle"
    r"|propose|suggère|devais|viens d|rentre|pars)\b)\p{L}+(e|s|x|ds|ts)\b(?! (pas|plus|jamais|rien)\b)",
)
VIDE = _motifs(
    r"^(oui|non|ok|okay|d'accord|entendu|ça marche|parfait|très bien|merci|will do|got it|sure"
    r"|okay, i'll do it|i'll do it|yes)[ ,.!]*$",
)
OUVERT = _motifs(
    r"\bon ne sait (pas|toujours pas|pas encore)\b",
    r"\b(on|nous) ignor(e|ons)\b",
    r"\breste (la question|à savoir|à voir|à confirmer|à définir|à trancher|à décider)\b",
    r"\btoujours pas (de réponse|répondu|reçu|confirmé|envoyé|tranché)\b",
    r"\bpas encore (de réponse|répondu|envoyé|reçu|confirmé|tranché|décidé|signé)\b",
    r"\b(rien n'est|ce n'est pas encore) (signé|décidé|tranché|validé|confirmé)\b",
    r"\b(point|question|sujet) (ouvert|en suspens|en attente)e?\b",
    r"\bon attend (sa|leur|la|une|toujours la) réponse\b",
    r"\b(il faut|faut) (l'accord|l'avis|la validation|le feu vert) d",
    r"\b(still )?(don't|do not) know (yet )?(whether|if|how|when|who|what|why)\b",
    r"\bstill (don't|do not) know\b",
    r"\b(haven't|have not|hasn't|has not) (yet )?(decided|confirmed|replied|answered|agreed|approved"
    r"|signed)\b",
    r"\bopen (point|question|issue)\b",
    r"\bto be (confirmed|decided|determined)\b",
    r"\b(no answer|no reply) yet\b",
    r"\bstill waiting (for|on)\b",
)
TECHNIQUE = _motifs(
    r"\b(m'entend\p{L}*|m'entendez|vous m'entendez|tu m'entends|vous me voyez|tu me vois|mon écran"
    r"|le son|ma caméra|mon micro|ça va|vous allez bien)\b",
    r"\b(hear me|see my screen|see me|you there|on mute|my camera|my audio|how are you)\b",
)
SANS_REPONSE = _motifs(
    r"\b(je ne sais pas|je sais pas|aucune idée|bonne question|je n'ai pas la réponse|on verra|à voir"
    r"|pas encore|il faudrait voir|je ne suis pas sûre?|ça dépend|je ne peux pas (te|vous) dire)\b",
    r"\b(i don't know|no idea|not sure|i'm not sure|good question|good point|we'll see|not yet"
    r"|that depends|it depends|let's move on|hard to say)\b",
    r"\b(n'a|n'ont|ont pas|hasn't|haven't) (toujours )?(pas )?(encore )?(répondu|replied|answered)\b",
    r"\b(personne n'a|personne ne sait|rien d'officiel|pour l'instant|on (en )?reparlera"
    r"|la prochaine fois|on manque de temps|pas le temps|on n'en est pas là)\b",
    r"\b(nobody (has|knows)|no one (has|knows)|nothing yet|no, nothing|for now|still waiting"
    r"|let's not get into|come back to (it|that)|figure (that|it) out|next time|no time)\b",
)
CHANGEMENT = _motifs(
    r"^(il y a aussi|autre point|autre sujet|deuxième point|troisième point|point suivant|passons"
    r"|on passe|bon, on passe)\b",
    r"^(next point|moving on|let's move on|another thing|next item|on another topic)\b",
)

MOTS_EN = frozenset(
    "the and you they we it's i'll i'm is are was to of that this with for on what don't can will be have".split()
)
MOTS_FR = frozenset(
    "le la les des et je tu il elle on nous vous ils un une est sont pas que qui dans pour avec ce ça c'est "
    "de du au".split()
)

_BLANCS = regex.compile(f"{_ESPACE}+")
_MOTS = regex.compile(r"[\p{L}\p{N}]+")
_MOTS_LETTRES = regex.compile(r"[\p{L}']+")
# Même résultat que le JavaScript, sans temps quadratique sur « !!!!!!!… » : une suite n'est lue qu'une fois
_FIN = regex.compile(f'(?<![.!?…])[.!?…]++["»”)]*+(?={_ESPACE})')
_INTERROGATIVE = regex.compile(rf"\?{_ESPACE}*$")
_BORDS = "\t\n\v\f\r \u00a0\u1680\u2028\u2029\u202f\u205f\u3000\ufeff" + "".join(map(chr, range(0x2000, 0x200B)))


@dataclass(frozen=True)
class Phrase:
    """Une phrase retenue. rang : place de la réplique dans la liste reçue."""

    genre: str
    rang: int
    debut: float
    intervenant: str
    texte: str


def normaliser(s: str) -> str:
    s = s.lower().replace("’", "'").replace("`", "'")
    return _BLANCS.sub(" ", s).strip(_BORDS)


def compter_mots(s: str) -> int:
    return len(_MOTS.findall(s))


def phrases(texte: str) -> list[str]:
    """Découpe sans rien modifier : chaque phrase est une sous-chaîne exacte."""
    sortie, depuis = [], 0
    for m in _FIN.finditer(texte):
        sortie.append(texte[depuis : m.end()].strip(_BORDS))
        depuis = m.end()
    sortie.append(texte[depuis:].strip(_BORDS))
    return [p for p in sortie if p]


def classer(phrase: str) -> str | None:
    """decision, action, question (point déclaré ouvert), demande (question posée), ou None."""
    s = normaliser(phrase)
    if not s or compter_mots(s) < 4 or _un(VIDE, s):
        return None
    if _un(RECAP, s):
        return "action" if _un(RECAP_ACTIONS, s) else "decision"
    interrogative = _INTERROGATIVE.search(s) is not None
    if interrogative and _un(TECHNIQUE, s):
        return None
    if _un(OUVERT, s):
        return "question"
    if not _un(PAS_MAINTENANT, s) and not _un(PROPOSITION, s):
        if _un(DECISION, s) and not interrogative:
            return "decision"
        if _un(ACTION, s):
            return "action"
        if _un(CONFIER_FR, s) and (interrogative or _un(QUAND, s)):
            return "action"
        if not interrogative and _un(SOI_FR, s) and _un(QUAND, s):
            return "action"
    if interrogative and compter_mots(s) >= 5:
        return "demande"
    return None


def semble_anglaise(s: str) -> bool:
    mots = _MOTS_LETTRES.findall(normaliser(s))
    en = sum(m in MOTS_EN for m in mots)
    return en >= 2 and en > sum(m in MOTS_FR for m in mots)


def extraire(repliques: Sequence[tuple[float, str, str]], langues: Sequence[str] = ()) -> list[Phrase]:
    """repliques : (début, intervenant, texte), dans l'ordre. langues : langues parlées, si connues."""
    sans_anglais = len(langues) > 0 and "en" not in langues
    plat = [
        Phrase(
            ("" if sans_anglais and semble_anglaise(p) else classer(p)) or "",
            rang,
            debut,
            qui,
            p,
        )
        for rang, (debut, qui, texte) in enumerate(repliques)
        for p in phrases(texte)
    ]
    sortie: list[Phrase] = []
    passees: set[int] = set()
    for i, f in enumerate(plat):
        if i in passees or not f.genre:
            continue
        if f.genre != "demande":
            sortie.append(f)
            continue
        # Question posée : ouverte si personne n'y répond, si la réponse est « je ne sais pas », si la
        # personne ajoute elle-même que le point n'est pas tranché, ou si l'on change de sujet.
        j = i + 1
        suite: list[int] = []
        while j < len(plat) and plat[j].intervenant == f.intervenant and plat[j].debut - f.debut < 20:
            suite.append(j)
            j += 1
        reponse = plat[j] if j < len(plat) and plat[j].debut - f.debut < 30 else None
        sienne = [k for k in suite if plat[k].genre == "question" or _un(SANS_REPONSE, normaliser(plat[k].texte))]
        ouverte = False
        if reponse:
            r = normaliser(reponse.texte)
            ouverte = _un(SANS_REPONSE, r) or _un(CHANGEMENT, r) or reponse.genre == "question"
        if reponse is None or sienne or ouverte:
            sortie.append(Phrase("question", f.rang, f.debut, f.intervenant, f.texte))
            passees.update(sienne)
            if ouverte and reponse and reponse.genre == "question":
                passees.add(j)
    return sortie
