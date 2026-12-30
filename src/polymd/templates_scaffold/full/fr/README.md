# __POLYMD_TITLE__ (`__POLYMD_CODE__`)

Ce dépôt de cours a été généré avec **PolyMD** (`--template full`).

## Structure du dépôt

Les 8 types de documents standardisés PolyMD sont inclus dès l'initialisation :

- `course.yaml` — Manifeste du cours (métadonnées, `theme`, `layout`, séances, ressources, évaluations).
- `lessons/01_intro.md` — Fiche de cours (`lesson`).
- `slides/session_01.md` — Source des diapositives Marp (`slides`).
- `slides/session_01.html` — Jeu de diapositives hors ligne précompilé minimal (à regénérer via `polymd build-slides .` ou CI).
- `labs/01_lab.md` — Fiche de TP avec commandes et fichiers téléchargeables (`lab`).
- `labs/starter_note.txt` — Pièce jointe téléchargeable référencée par `labs/01_lab.md`.
- `assessments/session_01_quiz.md` — Quiz formatif interactif (`quiz`).
- `solutions/01_solution.md` — Corrigé officiel (`solution`).
- `docs/cheatsheet.md` — Page de ressource libre (`page`).
- `data/references/sample_item.md` — Entrée de collection documentaire recherchable (`collection`).
- `assessments/rubric.md` — Grille d'évaluation du projet (`page`).
- `assessments/peer_review.md` — Protocole de revue par les pairs (`page`).
- `assessments/final_exam.md` — Examen final sommatif à tentative unique avec question bonus (`quiz`).
- `evaluations/2026/README.md` — Synthèse des évaluations de cohorte (`report`).
- `evaluations/2026/report_team_alpha.md` — Exemple de rapport d'évaluation d'équipe (`report`).
- `.forgejo/workflows/build-slides.yml` — Workflow Forgejo Actions pour compiler les slides Marp.
- `.github/workflows/build-slides.yml` — Workflow GitHub Actions pour compiler les slides Marp.

## Prochaines étapes

1. Valider strictement le dépôt de cours :

   ```bash
   polymd validate --strict .
   ```

2. Compiler les slides Marp en HTML complet et PDF localement (optionnel — les workflows CI s'en chargent à chaque push) :

   ```bash
   polymd build-slides .
   ```

   Une fois `slides/session_01.pdf` généré, déclarez `pdf: "slides/session_01.pdf"` dans `sessions[0].slides` de `course.yaml`.

3. Prévisualiser le cours localement :

   ```bash
   polymd serve --course .
   ```
