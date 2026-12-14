A fused value counts as correct when it matches the expected value
under the comparison for its attribute — not by string equality.
Attributes not listed are not part of the fusion score.

| attribute | how it is compared |
|---|---|
| `name` | token-based: word order and punctuation ignored |
| `platform` | exact match after trimming |
| `developer` | exact match after trimming |
| `releaseYear` | compared by YEAR only |
| `ESRB` | exact match after trimming |
| `criticScore` | +/- 1 (absolute) |
| `userScore` | +/- 0.1 (absolute) |
| `genres` | compared as a SET — every expected member must be present; extra members are allowed |
| `publisher` | token-based: word order and punctuation ignored |

Use these SAME comparisons when you evaluate your own fusion.