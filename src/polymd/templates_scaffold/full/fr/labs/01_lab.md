---
title: "TP 1 : Explorer votre dépôt de cours"
commands:
  - label: "Valider strictement le manifeste et les documents"
    command: "polymd validate --strict ."
  - label: "Prévisualiser le cours localement"
    command: "polymd serve --course ."
downloads:
  - label: "Note de départ (TXT)"
    path: "labs/starter_note.txt"
    archive: false
---

## Objectifs

1. Inspecter `course.yaml` et adapter les métadonnées, `theme` et `layout` à votre cours.
2. Télécharger la note de départ fournie et la remplacer par vos propres fichiers.
3. Lancer `polymd validate --strict .` pour vérifier l'absence d'erreurs et d'avertissements.
