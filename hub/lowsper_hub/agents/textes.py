"""Textes fixes des documents préparés, dans la langue de l'espace."""

TEXTES = {
    "fr": {
        "decision": "Décisions",
        "action": "Actions",
        "risque": "Risques",
        "question": "Questions ouvertes",
        "synthese": "Synthèse",
        "synthese_note": "_Phrases rédigées par l'IA locale à partir des citations ci-dessous, contrôlées mot à mot._",
        "aucun": "_Aucun élément retenu._",
        "non_precise": "non précisé",
        "qui": "Qui",
        "quoi": "Quoi",
        "quand": "Échéance",
        "statut": "État",
        "reunion": "Réunion",
        "reunions": "Réunions",
        "projet": "Projet",
        "source": "Source",
        "suivi_objet": "Suivi : {titre}",
        "bonjour": "Bonjour,",
        "suivi_intro": "Voici ce qui a été retenu de la réunion « {titre} »{date}.",
        "suivi_date": " du {date}",
        "suivi_fin": "Merci de signaler toute erreur ou tout oubli.",
        "definition": "Définition dite en réunion",
        "reporting": "État d'avancement : {projet}",
        "marquants": "Faits marquants",
        "ouvertes": "Actions ouvertes",
        "retard": "Actions en retard",
        "faites": "Actions terminées",
        "autres": "Autres actions",
        "ouverte": "ouverte",
        "faite": "faite",
        "abandonnee": "abandonnée",
        "arrete": "Situation au {date}.",
        "remplacee": "remplacée depuis",
        "transcription": "Transcription",
        "transcriptions": "Transcriptions",
        "moment": "Moment marqué à {t}",
    },
    "en": {
        "decision": "Decisions",
        "action": "Actions",
        "risque": "Risks",
        "question": "Open questions",
        "synthese": "Summary",
        "synthese_note": "_Sentences written by the local AI from the quotes below, checked word by word._",
        "aucun": "_Nothing kept._",
        "non_precise": "not specified",
        "qui": "Who",
        "quoi": "What",
        "quand": "Due",
        "statut": "Status",
        "reunion": "Meeting",
        "reunions": "Meetings",
        "projet": "Project",
        "source": "Source",
        "suivi_objet": "Follow-up: {titre}",
        "bonjour": "Hello,",
        "suivi_intro": "Here is what was kept from the meeting “{titre}”{date}.",
        "suivi_date": " of {date}",
        "suivi_fin": "Please point out any mistake or omission.",
        "definition": "Definition given in a meeting",
        "reporting": "Progress report: {projet}",
        "marquants": "Highlights",
        "ouvertes": "Open actions",
        "retard": "Overdue actions",
        "faites": "Completed actions",
        "autres": "Other actions",
        "ouverte": "open",
        "faite": "done",
        "abandonnee": "dropped",
        "arrete": "Situation on {date}.",
        "remplacee": "replaced since",
        "transcription": "Transcript",
        "transcriptions": "Transcripts",
        "moment": "Moment marked at {t}",
    },
}
# Dossiers du coffre, un par type de fiche
DOSSIERS = {
    "fr": {
        "decision": "Décisions", "action": "Actions", "risque": "Risques", "question": "Questions",
        "compte_rendu": "Réunions", "projet": "Projets", "personne": "Personnes", "terme": "Termes",
        "reporting": "Reporting", "email": "Brouillons",
    },
    "en": {
        "decision": "Decisions", "action": "Actions", "risque": "Risks", "question": "Questions",
        "compte_rendu": "Meetings", "projet": "Projects", "personne": "People", "terme": "Terms",
        "reporting": "Reporting", "email": "Drafts",
    },
}  # fmt: skip


def horodatage(s: float) -> str:
    s = int(max(0, s))
    return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def titre_reunion(titre: str, date: str | None) -> str:
    return (f"{date} {titre}" if date and date not in titre else titre)[:200]
