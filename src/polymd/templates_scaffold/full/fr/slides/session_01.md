---
marp: true
theme: default
paginate: true
size: 16:9
header: "Séance 1"
footer: "Propulsé par PolyMD"
---

<!-- _class: lead -->

# Démarrer avec PolyMD

**Séance 1 — Jeu de diapositives Marp de démarrage**

<!--
Bienvenue dans votre nouveau cours PolyMD généré par `polymd init`.
Modifiez slides/session_01.md puis recompilez avec `polymd build-slides` ou via la CI.
-->

---

## Structure du dépôt de cours

- `course.yaml` déclare les séances, ressources, évaluations, thème et mise en page
- `lessons/` rassemble les fiches de cours avec sommaire automatique
- `slides/` contient les sources Marp et les présentations HTML/PDF précompilées
- `labs/`, `solutions/`, `docs/`, `data/` et `evaluations/` complètent les 8 types

<!--
Présentez rapidement l'organisation des dossiers aux étudiants ou co-auteurs.
Chaque fichier reste directement lisible sur Forgejo ou GitHub.
-->

---

## Les 8 types de documents PolyMD

| Espace | Types de documents |
| --- | --- |
| Séance | `lesson`, `slides`, `lab`, `quiz`, `solution` |
| Ressources | `page`, `collection` |
| Évaluations | `report` (ainsi que `rubric`, `peer_review`, `final_exam`) |

<!--
Rappelez que chaque type de document est optionnel dans course.yaml.
Ce modèle de démarrage les illustre tous pour faciliter la prise en main.
-->

---

## Configuration déclarative du thème

```yaml
schema_version: "1"
language: "fr"
theme:
  accent: "#1e3a8a"
  accent_dark: "#93c5fd"
  mode: "auto"
  font: "editorial"
```

- Les couleurs d'accent clair et sombre respectent le **contraste WCAG AA** (`>= 4,5:1`)
- Exécutez `polymd validate --strict .` avant chaque envoi

<!--
Expliquez le principe du thème déclaratif sans CSS personnalisé (ADR-0008).
La validation stricte détecte les liens cassés, assets manquants et contrastes insuffisants.
-->

---

## Compilation locale et en CI

```bash
# Valider strictement l'ensemble du cours
polymd validate --strict .

# Recompiler les présentations Marp (HTML et PDF)
polymd build-slides .

# Prévisualiser le cours en local
polymd serve --course .
```

- Des workflows prêts à l'emploi compilent vos slides sur **Forgejo Actions** et **GitHub Actions**

<!--
Rappelez que la précompilation garde le conteneur serveur léger et 100 % Python,
sans dépendance Node.js au runtime (ADR-0003).
-->

---

## Prochaines étapes

1. Adaptez `title`, `code` et `organization` dans `course.yaml`
2. Personnalisez ce diaporama et `lessons/01_intro.md`
3. Ajoutez vos questions dans `assessments/session_01_quiz.md`
4. Poussez sur votre dépôt Git et déclarez-le dans `polymd.yaml`

<!--
Terminez la séance 1 en invitant les participants à lancer `polymd serve --course .`
pour tester les onglets Fiche, Slides, TP, Quiz et Évaluations.
-->
