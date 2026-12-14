A fused value counts as correct when it matches the expected value
under the comparison for its attribute — not by string equality.
Attributes not listed are not part of the fusion score.

| attribute | how it is compared |
|---|---|
| `name` | token-based: word order and punctuation ignored |
| `revenue` | 2% (relative) |
| `assets` | 2% (relative) |
| `keypeople` | compared as a SET of names — every name must match, in any order, ignoring case and accents; a JSON list and a single name are the same set |
| `founded` | compared by YEAR only |
| `country` | token-based: word order and punctuation ignored |
| `city` | token-based: word order and punctuation ignored |
| `industry` | exact match after trimming |

Use these SAME comparisons when you evaluate your own fusion.