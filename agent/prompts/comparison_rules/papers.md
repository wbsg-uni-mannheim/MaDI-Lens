A fused value counts as correct when it matches the expected value
under the comparison for its attribute — not by string equality.
Attributes not listed are not part of the fusion score.

| attribute | how it is compared |
|---|---|
| `type` | exact match after trimming |
| `title` | token-based after folding Unicode variants (dashes, ligatures) and case; punctuation is NOT ignored |
| `authors` | compared as a SET of names — every name must match by its word tokens (initials with or without dots, any name order) |
| `publication_year` | compared by YEAR only |
| `journal` | token-based: word order and punctuation ignored |
| `volume` | exact match after trimming |
| `issue` | exact match after trimming |
| `first_page` | exact match after trimming |
| `last_page` | exact match after trimming |
| `referenced_works_count` | exact match after trimming |
| `cited_by_count` | +/- 2 or 10% of the expected value, whichever is larger |

Use these SAME comparisons when you evaluate your own fusion.