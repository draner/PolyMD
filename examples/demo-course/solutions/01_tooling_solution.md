---
title: "Solution 1: Tooling, Validation & Packaging"
duration: "20m"
summary: "Reference implementation for Lab 1 metrics analysis and greeting formatting."
---

# Solution 1 — Tooling, Validation & Packaging

Below is a concise reference solution matching Lab 1 objectives.

![PolyMD Architecture](../assets/architecture.svg)

## Reference Metrics Script

```python
import json
from pathlib import Path

data = json.loads(Path("labs/data/sample_metrics.json").read_text(encoding="utf-8"))
scores = [team["score"] for team in data["teams"]]
mean_score = sum(scores) / len(scores)
print(f"Cohort mean: {mean_score:.2f} / {data['max_score']:.1f}")
```

> [!NOTE] Expected Output
> For the three sample teams (`18.0`, `18.0`, `15.5`), the cohort mean is **`17.17 / 20.0`**, above the `16.0` target threshold.
