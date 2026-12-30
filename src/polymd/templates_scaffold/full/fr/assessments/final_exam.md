---
title: "Examen final sommatif du cours"
single_attempt: true
max_score: 2
bonus_from: 3
---

## Partie 1 : Concepts fondamentaux

#### Question 1 : Thème déclaratif
**Comment les styles visuels d'un cours sont-ils personnalisés dans PolyMD `v0.2.0` ?**
- [ ] A) En ajoutant des fichiers `custom_css` arbitraires dans le dépôt du cours
- [x] B) Grâce aux jetons validés `theme:` et `layout:` dans `course.yaml`
- [ ] C) En surchargeant les gabarits Jinja2 de la plateforme dans `templates/`
- [ ] D) En liant des feuilles de style CDN externes

> **Answer: B**
> *Explanation:* PolyMD impose des jetons déclaratifs validés par Pydantic pour préserver le rendu hors ligne, le mode sombre et le contraste WCAG AA.

#### Question 2 : Syntaxe des quiz
**Quelle syntaxe de marqueur de réponse fonctionne de manière identique dans toutes les langues d'interface ?**
- [x] A) Les cases `- [x]` et les citations canoniques anglaises `> **Answer: X**` / `> *Explanation:*`
- [ ] B) Des expressions régulières traduites pour chaque nouvelle langue
- [ ] C) Des blocs HTML `<script>` dans le fichier Markdown
- [ ] D) Des commentaires en ligne dans `course.yaml`

> **Answer: A**
> *Explanation:* La syntaxe Markdown des quiz est fixe et indépendante de la langue d'interface afin que les dépôts de cours restent portables.

## Partie 2 : Défi bonus

#### Question 3 : Validation stricte
**Que fait `polymd validate --strict .` lorsqu'un avertissement est émis ?**
- [x] A) Termine avec le code `1` pour que la CI détecte tôt les avertissements
- [ ] B) Supprime le fichier à l'origine de l'avertissement
- [ ] C) Ignore les avertissements et termine avec le code `0`
- [ ] D) Désactive l'analyse du frontmatter

> **Answer: A**
> *Explanation:* Le mode strict promeut les avertissements (comme des slides non compilées ou des métadonnées de collection manquantes) en erreurs bloquantes (code de sortie `1`).
