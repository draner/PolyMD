---
id: "REF-02"
title: "Precompiled Marp Slides & CI"
category: "authoring"
tags: ["markdown", "slides", "ci"]
summary: "Keeping the PolyMD runtime lightweight by compiling Marp HTML and PDF decks in Forgejo or GitHub CI."
metadata:
  level: "Beginner"
  reading_time: "4 min"
---

## Overview

Instead of shipping Node.js and Chromium inside the web server container, authors commit precompiled `.html` and `.pdf` slide artifacts built locally via `polymd build-slides` or automatically via the bundled CI workflows.
