"""Sorting with words and weights. Nothing leaves the computer, and every choice can be explained.

It is the engine used when no AI is set up, and the one that takes over when the AI does not answer.
"""
from __future__ import annotations

import re

from i18n import Language
from sorting import Message, Order, Sorting, language_of

# Weight 3: enough on its own. Weight 2: it takes two. Weight 1: it only leans one way.
WORDS = {
    "delivery": [
        (3, r"deliver(?:y|ed|ies|ing)?|livraisons?|livr[ée]e?s?|livrer|livreurs?|shipp?(?:ed|ing|ment)?|expédi\w+|"
            r"tracking|suivi du colis|drivers?|chauffeurs?|transporteur|carrier|courier"),
        (2, r"parcels?|colis|vans?|trucks?|camion|transport|arrived?|arrivée?s?|où en est|where is my|new address|"
            r"nouvelle adresse|aucune nouvelle|pas de nouvelles|no news|toujours rien reçu|personne n'est venu|"
            r"nobody came|come back|collect|pick (?:it )?up|venir chercher|come in|when will|put it together|montage"),
        (1, r"orders?|commandé?e?|lost|perdu|étage|floor|moving|déménage\w*|décaler|entrance|entrée|at home|chez moi"),
    ],
    "repair": [
        (3, r"broken?|cassée?s?|fendue?s?|fissur\w+|cracks?(?:ed)?|décrochée?|défauts?|defects?|defective|rayures?|rayée?s?|"
            r"scratch\w*|repairs?|réparer|réparation|tordue?s?|bent|a cédé|collapsed|sharp|coupante?|wobbl\w+|bancale?"),
        (2, r"stuck|coincée?|does not close|doesn't close|ne ferme (?:plus|pas)|ne tient (?:plus|pas)|loose|desserrée?|"
            r"charnières?|hinges?|screws?|vis|chevilles|missing|il manque|manque le|warranty|garantie|frotte|wearing off|"
            r"stains?|tache|damaged?|abîmée?s?|spilled|replaced|noise|grince"),
        (1, r"drawers?|tiroirs?|legs?|pieds?|glass|vitre|plateau|doors?|portes?|edge|handle|poignée"),
    ],
    "invoice": [
        (3, r"invoic\w+|factur\w+|refund\w*|rembours\w+|accounts? department|comptabilité|accountant|comptable|"
            r"charged|débitée?s?|receipts?|credit note|avoir de|un avoir|instal+ments|en plusieurs fois"),
        (2, r"paid|payée?s?|paiements?|payments?|VAT|TVA|remise|discount|bank account|bank transfer|virement|"
            r"my card|ma carte|our books|double"),
        (1, r"amount|montant|relevé|statement|annul\w+|euros?|compte"),
    ],
    "quote": [
        (3, r"quotes?|quotation|devis|estimates?|sur mesure|made to measure|bespoke|price list|custom|tarifs?|"
            r"how much would|what would it cost|would it cost|combien coûte\w*|quel serait le prix"),
        (2, r"prices?|prix|cost|budget|how much|combien|proposition|we are looking for|nous aimerions|nous cherchons|"
            r"could you make|pouvez-vous fabriquer|we need|nous rénovons|architecte|interior designer"),
        (1, r"walnut|noyer|oak|chêne|measurements|dimensions|desks?|bureaux|mur|cm|restaurant|hotel|hôtel|for \d+ people"),
    ],
    "other": [
        (3, r"candidature|\bCV\b|job|emploi|stage|apprenti\w*|apprenticeship|horaires|opening hours|interview|magazine|"
            r"visiter|visite|remercier|poste en atelier|newsletter|unsubscribe|désabonner|association|charity|"
            r"oublié (?:une?|mon|ma|mes)|left my|partnership|partenariat"),
        (2, r"ouvert|open on|élèves|students|dons?|donate|équipe : la pose|thank your team|well done|bravo"),
    ],
}
TODAY = (
    r"urgent|urgence|aujourd'hui|today|tonight|ce soir|this morning|this afternoon|ce matin|cet après-midi|cette nuit|"
    r"right now|immediately|tout de suite|tomorrow|demain|dangereux|dangerous|failli tomber|sharp|hurt|blessée?|"
    r"(?:cut|coupé) (?:my|his|her|le|la|sa)|a cédé|bloque|vite"
)
WEEK = (
    r"this week|next week|cette semaine|semaine (?:prochaine|suivante)|(?:before|avant) (?:monday|friday|vendredi|lundi)|"
    r"(?:on|for) (?:monday|tuesday|wednesday|thursday|friday)|avant le \d+|before \d+|still|toujours|yet|twice|deux fois|"
    r"reminder|relance|returned|received last week|rayure|tordue|missing|il manque|n'apparaît pas|ne le vois pas|"
    r"quand même|has not moved|every week|ne ferme plus|only (?:two|three|four|half)|when will|aucune nouvelle|vendredi"
)
NO_RUSH = r"no rush|no hurry|rien ne presse|pas pressée?|before the end of|when you have time"

# What a first draft says: with the order when we have it, without it otherwise.
DRAFTS = {
    ("delivery", "en"): ("Your order {id}, {item}, {state}.",
                         "Could you give us your order number, so that we can see where it is?"),
    ("delivery", "fr"): ("Votre commande {id}, {item}, {state}.",
                         "Pouvez-vous nous donner votre numéro de commande, pour que nous voyions où elle en est ?"),
    ("repair", "en"): ("We are sorry about this. We have your order {id}, {item}, in front of us. Could you send us "
                       "a photo? A colleague will then tell you whether we repair or replace it.",
                       "We are sorry about this. Could you send us a photo and your order number? "
                       "A colleague will then tell you whether we repair or replace it."),
    ("repair", "fr"): ("Nous sommes désolés. Nous avons votre commande {id}, {item}, sous les yeux. Pouvez-vous nous "
                       "envoyer une photo ? Un collègue vous dira ensuite si nous réparons ou remplaçons.",
                       "Nous sommes désolés. Pouvez-vous nous envoyer une photo et votre numéro de commande ? "
                       "Un collègue vous dira ensuite si nous réparons ou remplaçons."),
    ("invoice", "en"): ("Our accounts department is checking your order {id} and will answer with the exact figures.",
                        "Our accounts department is checking and will answer with the exact figures."),
    ("invoice", "fr"): ("Notre comptabilité vérifie votre commande {id} et vous répondra avec les chiffres exacts.",
                        "Notre comptabilité vérifie et vous répondra avec les chiffres exacts."),
    ("quote", "en"): ("", "Thank you for thinking of us. To prepare your quote, could you confirm the sizes, "
                          "the wood and the delivery address?"),
    ("quote", "fr"): ("", "Merci d'avoir pensé à nous. Pour préparer votre devis, pouvez-vous nous confirmer "
                          "les dimensions, le bois et l'adresse de livraison ?"),
    ("other", "en"): ("", "Thank you for your message. We have passed it on to the right person."),
    ("other", "fr"): ("", "Merci pour votre message. Nous l'avons transmis à la bonne personne."),
}
FRAME = {"en": "Hello {name},\n\n{text}\n\nKind regards,\nThe Orvane team",
         "fr": "Bonjour {name},\n\n{text}\n\nCordialement,\nL'équipe Orvane"}
STATES = {
    "making": ("is still in our workshop. It should leave on {date}",
               "est encore à l'atelier. Le départ est prévu le {date}"),
    "on_the_way": ("has left our workshop. Delivery is planned on {date}",
                   "a quitté l'atelier. La livraison est prévue le {date}"),
    "delivered": ("was delivered on {date}", "a été livrée le {date}"),
}


def sort(message: Message, order: Order | None = None) -> Sorting:
    scores, words = {}, {}
    for topic, groups in WORDS.items():
        # Repeating a word does not make a message more about it: each one counts once.
        found = {hit[0].lower(): (weight, hit[0]) for weight, pattern in groups
                 for hit in _find(pattern, message.text)}
        scores[topic] = sum(weight for weight, _ in found.values())
        words[topic] = [text for _, text in sorted(found.values(), key=lambda pair: -pair[0])]
    first, second = sorted(scores, key=scores.get, reverse=True)[:2]
    sure = scores[first] >= 3 and scores[first] >= scores[second] + 2
    topic = first if scores[first] else "other"
    urgency, urgency_words = urgency_of(message.text)
    return Sorting(topic, urgency, sure, words[topic][:4], urgency_words, draft(message, topic, order))


def urgency_of(text: str) -> tuple[str, list[str]]:
    for urgency, pattern in (("later", NO_RUSH), ("today", TODAY), ("week", WEEK)):
        found = dict.fromkeys(hit[0] for hit in _find(pattern, text))
        if found:
            return urgency, list(found)[:3]
    return "later", []


def draft(message: Message, topic: str, order: Order | None) -> str:
    """A first draft that only says what the order file says. A person reads it before it leaves."""
    language = language_of(message.text)
    french = language == "fr"
    with_order, text = DRAFTS[topic, language]
    if order and with_order:
        state = STATES[order.state][french].format(date=Language({}, language).day(order.day))
        text = with_order.format(id=order.id, item=order.item[french], state=state)
    return FRAME[language].format(name=message.name.split()[0], text=text)


def _find(pattern: str, text: str):
    return re.finditer(rf"(?i)(?<!\w)(?:{pattern})(?!\w)", text)
