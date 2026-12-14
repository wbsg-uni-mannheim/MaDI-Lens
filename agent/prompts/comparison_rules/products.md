A fused value counts as correct when it matches the expected value
under the comparison for its attribute — not by string equality.
Attributes not listed are not part of the fusion score.

| attribute | how it is compared |
|---|---|
| `brand` | equal ignoring case (trimmed) |
| `product_type` | equal ignoring case (trimmed) |
| `vram_gb` | 2% (relative) |
| `storage_gb` | 2% (relative) |
| `read_speed_mb_s` | 2% (relative) |
| `write_speed_mb_s` | 2% (relative) |
| `width_mm` | 2% (relative) |
| `length_mm` | 2% (relative) |
| `height_mm` | 2% (relative) |
| `weight_g` | 2% (relative) |
| `chipset_name` | string match that also requires the numeric tokens to agree |
| `bus_type` | string match requiring numeric tokens to agree, after mapping USB-IF renames to one name (USB 3.0 = USB 3.1 Gen 1 = USB 3.2 Gen 1; USB 3.1 Gen 2 = USB 3.2 Gen 2) |
| `interface_type` | string match that also requires the numeric tokens to agree |
| `memory_type` | string match that also requires the numeric tokens to agree |
| `model` | equal after lowercasing and collapsing punctuation/spacing |
| `model_number` | equal after lowercasing and collapsing punctuation/spacing |
| `storage_connection_type` | token-based: word order and punctuation ignored |
| `color` | equal ignoring case (trimmed) |
| `form_factor` | exact match after trimming |

Use these SAME comparisons when you evaluate your own fusion.