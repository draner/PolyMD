# __POLYMD_TITLE__ (`__POLYMD_CODE__`)

Ce dépôt de cours a été généré avec **PolyMD**.

## Structure du dépôt

- `course.yaml` — Manifeste du cours (métadonnées, séances, ressources, thème).
- `lessons/01_intro.md` — Fiche de cours (`lesson`).
- `slides/session_01.md` — Source des diapositives Marp (`slides`).
- `labs/01_lab.md` — Fiche de TP avec commandes et fichiers téléchargeables (`lab`).
- `assessments/session_01_quiz.md` — Quiz formatif interactif (`quiz`).
- `solutions/01_solution.md` — Corrigé officiel (`solution`).
- `docs/cheatsheet.md` — Page de ressource libre (`page`).
- `data/references/` — Collection documentaire recherchable (`collection`).
- `.forgejo/workflows/build-slides.yml` — Workflow Forgejo Actions pour compiler les slides Marp.
- `.github/workflows/build-slides.yml` — Workflow GitHub Actions pour compiler les slides Marp.

## Prochaines étapes

1. Valider le dépôt de cours :

   ```bash
   polymd validate .
   ```

2. Compiler les slides Marp localement (optionnel — les workflows CI s'en chargent à chaque push) :

   ```bash
   polymd build-slides .
   ```

   Une fois `slides/session_01.html` et `slides/session_01.pdf` générés, déclarez-les dans `sessions[0].slides` de `course.yaml`.

3. Prévisualiser le cours localement :

   ```bash
   polymd serve --course .
   ```
