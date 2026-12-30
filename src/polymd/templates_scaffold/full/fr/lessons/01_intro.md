---
title: "Démarrer avec PolyMD"
duration: "45m"
summary: "Présentation de la structure du dépôt de cours et des conventions Markdown."
---

# Démarrer avec PolyMD

Bienvenue dans cette fiche de cours de démarrage rédigée en Markdown standard.

> [!TIP]
> Tous les fichiers restent parfaitement lisibles directement sur Forgejo, GitHub et Obsidian.

## Objectifs pédagogiques

- [x] Comprendre comment `course.yaml` déclare séances, ressources et évaluations.
- [ ] Personnaliser les blocs déclaratifs `theme` et `layout` avec des couleurs conformes WCAG AA.
- [ ] Versionner les slides précompilées et les fichiers de TP téléchargeables.

## Vue d'ensemble des documents

| Type de document | Emplacement | Rôle |
| --- | --- | --- |
| `lesson` | `lessons/01_intro.md` | Fiche de cours détaillée avec sommaire |
| `slides` | `slides/session_01.md` | Présentation Marp et sortie HTML |
| `lab` | `labs/01_lab.md` | Instructions pratiques et téléchargements |
| `quiz` | `assessments/` | Quiz formatifs et examen final corrigés côté serveur |
| `solution` | `solutions/01_solution.md` | Corrigé officiel contrôlé par Drip Content |
| `page` | `docs/`, `assessments/` | Aide-mémoire, grille et revue par les pairs |
| `collection` | `data/references/` | Catalogue Markdown recherchable et filtrable |
| `report` | `evaluations/2026/` | Rapports d'évaluation de cohorte classés |

## Exemple de code

```python
def saluer(nom: str) -> str:
    return f"Bonjour, {nom} !"
```
