---
title: "Quiz de la séance 1"
single_attempt: false
---

## Concepts clés

#### Question 1 : Fichier manifeste du cours
**Quel fichier définit les métadonnées et les séances d'un cours PolyMD ?**
- [ ] A) `polymd.yaml`
- [x] B) `course.yaml`
- [ ] C) `syllabus.json`
- [ ] D) `README.md`

> **Answer: B**
> *Explanation:* Chaque dépôt de cours fournit un manifeste `course.yaml` décrivant ses métadonnées, sa langue, son thème, sa mise en page, ses séances, ses ressources, ses évaluations et ses réglages par défaut.

#### Question 2 : Slides précompilées
**Où est-il recommandé de compiler les diapositives Marp ?**
- [ ] A) Dans le navigateur à l'exécution
- [x] B) Dans les workflows CI (Forgejo/GitHub Actions) ou localement via `polymd build-slides`
- [ ] C) Dans la base de données SQLite
- [ ] D) Elles ne peuvent pas être compilées en PDF

> **Answer: B**
> *Explanation:* La précompilation garde l'image runtime PolyMD légère, sans Node.js ni Chromium headless.
