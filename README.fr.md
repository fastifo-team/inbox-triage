# Tri de la boîte commune

**Une boîte e-mail partagée qui se trie toute seule : de quoi parle chaque message, sous quel délai répondre, et un brouillon de réponse qu'une personne relit et envoie.**

[English version](README.md). Une démonstration de [Fastifo](https://fastifo.com) : l'entreprise Orvane, ses clients et leurs messages sont inventés.

![Un message, avec les mots qui ont décidé de son tri surlignés](docs/fr.png)

## Ce que ça change

- **L'urgent d'abord.** Une étagère décrochée du mur dans une maison avec des enfants passe avant une rayure sur un plateau de table.
- **Il dit pourquoi.** Les mots qui ont décidé sont surlignés dans le message : en jaune pour le sujet, en corail pour l'urgence. Un clic corrige une erreur.
- **Il dit quand il ne sait pas.** Les messages douteux attendent une personne en haut de la liste, au lieu de se perdre dans la mauvaise pile.
- **La réponse est préparée, jamais envoyée seule.** Le programme retrouve la commande, écrit un brouillon dans la langue du client, et attend que quelqu'un l'envoie.
- **Les données personnelles restent chez vous.** Avant qu'un texte parte vers une IA, les noms, adresses e-mail, numéros de téléphone et de compte sont remplacés par des codes. Ils reprennent leur place dans la réponse.

## Deux moteurs, et de quoi compter

Le tri est fait par des règles de mots, gratuites et exécutées sur votre propre machine, ou par Claude, l'IA d'Anthropic. Est-il bon ? Le programme est livré avec l'outil qui compte :

| Les règles de mots, sur | Messages | Juste | Laissé à une personne | Faux |
|---|---|---|---|---|
| les messages qui ont servi à les écrire | 64 | 62 | 2 | 0 |
| des messages écrits ensuite | 24 | 2 | 22 | 0 |

C'est la deuxième ligne qu'il faut croire. Les règles reconnaissent ce qu'on leur a appris, et laissent le reste à une personne plutôt que de se tromper. L'IA est là pour ce reste. Nous l'avons testée avec un faux service, sans l'avoir encore mesurée sur le vrai : `python3 evaluate.py --engine claude` le fait, à raison d'une demande payante par message.

## L'essayer

Il faut Python 3.10 ou plus récent, et rien d'autre. Sous Windows, écrivez `python` au lieu de `python3`.

```bash
git clone https://github.com/fastifo-team/inbox-triage.git
cd inbox-triage
python3 app.py
```

Ouvrez ensuite http://127.0.0.1:8000, cliquez sur « Écrire un message d'essai » et plaignez-vous de la commande 4806. Vous verrez comment votre message est trié, et pourquoi.

Pour trier avec l'IA :

```bash
pip install anthropic
ant auth login   # ou la variable ANTHROPIC_API_KEY ; l'outil ant : https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python3 app.py --engine claude
```

Chaque message fait alors une demande payante, à commencer par les seize de la démonstration si c'est le premier démarrage.

![Un message trop court pour être trié : le programme le dit et laisse le choix à une personne](docs/detail-fr.png)

## Quand ça se passe mal

| Ce qui arrive | Ce que fait le programme |
|---|---|
| L'IA ne répond pas | Les règles de mots prennent le relais, et la page dit lequel des deux a trié le message |
| L'IA donne une raison qui n'est pas dans le message | La raison est écartée. Sans aucune vraie raison, le message va à une personne |
| Un brouillon contient un chiffre absent du message et de la commande | Il est signalé avant le départ de la réponse |
| Deux personnes répondent au même message en même temps | Une seule réponse part |
| Le disque est plein au mauvais moment | Le message reste ouvert : rien n'est dit envoyé quand ce n'est pas vrai |

## Dans votre entreprise

Nous le brancherions sur votre boîte (Microsoft 365, Gmail ou une autre) et sur votre logiciel de commandes, avec vos propres sujets et votre propre ton. On commence par compter sur vos vrais messages : c'est ce qui dit si les règles suffisent ou si l'IA vaut son prix.

Ce qui manque ici : la connexion, et l'envoi réel. Les réponses restent dans un dossier, sous forme d'e-mails prêts à partir. `python3 app.py import DOSSIER` lit des messages enregistrés en fichiers `.eml` et les ajoute aux messages inventés. Une limite connue : une adresse postale écrite dans le texte d'un message n'est pas cachée à l'IA.

## À l'intérieur

Du Python, avec sa seule bibliothèque standard, et la bibliothèque officielle d'Anthropic si vous choisissez l'IA. Le code et ses commentaires sont en anglais.

| Fichier | Ce qu'il contient |
|---|---|
| [sorting.py](sorting.py) | Ce qu'est un tri, et le masque qui cache les données personnelles |
| [rules_engine.py](rules_engine.py), [claude_engine.py](claude_engine.py), [engines.py](engines.py) | Les deux moteurs, et le passage de l'un à l'autre |
| [evaluate.py](evaluate.py), [samples](samples) | La mesure, et les 88 messages avec leur bonne réponse |
| [triage.py](triage.py) | Les e-mails lus et écrits, les corrections, les brouillons, gardés dans SQLite |
| [app.py](app.py), [pages.py](pages.py), [texts.py](texts.py) | Les pages, en français et en anglais |
| [demo.py](demo.py) | Les messages inventés |
| [web.py](web.py), [i18n.py](i18n.py) | La petite base commune à nos démonstrations |

`python3 -m unittest` lance les 59 tests.

## Contact

Votre boîte commune déborde ? [Écrivez-nous](https://fastifo.com/contact).

© 2026 Fastifo. Vous pouvez lire et exécuter ce code pour juger de notre travail. Pour tout autre usage, [demandez-nous](LICENSE).
