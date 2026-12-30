# ADR-0009: Decoupled Dynamic UI Locales and Fixed Markdown Syntax

- **Status**: Accepted
- **Date**: 2026-12-30

## Context

`v0.1.0` hardcodes supported languages to `en` and `fr` across configuration literals and `src/polymd/i18n/`, while `src/polymd/markdown/quiz.py` recognizes both English (`> **Answer: X**`, `> *Explanation:*`) and historical French (`> **Réponse exacte : X**`, `> *Explication pédagogique :*`) blockquote markers. Community interest in additional languages risks coupling every new UI translation to changes in Python schemas and Markdown parsers.

## Decision

PolyMD **strictly decouples dynamic UI Locales from Markdown document syntax**:

1. **Dynamic UI Locale discovery** (post-`v0.2.0`): Adding a new **UI Locale** requires only a YAML catalog file (`src/polymd/i18n/<code>.yaml`) discovered dynamically at runtime with automatic key fallback to `en`. Hardcoded language `Literal` restrictions will be lifted in favor of catalog discovery and completeness checks.
2. **Fixed, locale-independent Markdown syntax**: Quiz authoring relies on universal `- [x]` checkboxes and canonical English `> **Answer: X**` / `> *Explanation:*` blockquotes regardless of the course's **UI Locale**. Historical French aliases (`> **Réponse exacte : X**` / `> *Explication pédagogique :*`) remain supported for backward compatibility, and future **UI Locales** must **not** introduce new parser regexes.

## Considered Options

- **Translating quiz Markdown markers for every new locale**: Rejected because it makes quiz files brittle across authoring tools, inflates parser regex complexity, and turns a simple YAML translation PR into a parser and test change.
- **Removing the French quiz aliases immediately**: Rejected because it would break existing French **Course Sources** for no operational benefit.

## Consequences

- **Positive**: Translating the PolyMD web interface into a new language becomes a self-contained YAML contribution with zero parser changes; course repositories remain portable across **UI Locales**.
- **Negative**: Non-English/non-French authors who prefer explicit answer blockquotes over `- [x]` checkboxes use the canonical English markers.
