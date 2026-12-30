---
id: "REF-01"
title: "Pydantic v2 Manifest Validation"
category: "architecture"
tags: ["python", "validation", "schemas"]
summary: "Validating polymd.yaml and course.yaml declaratively with strict path confinement."
metadata:
  level: "Intermediate"
  reading_time: "5 min"
---

## Overview

PolyMD validates both `polymd.yaml` and `course.yaml` with **Pydantic v2** models before serving a course or running Git syncs. All relative path fields reject `..` traversal, null bytes, and absolute prefixes.
