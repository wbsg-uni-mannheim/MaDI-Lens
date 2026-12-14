"""Step 3: schema mapping (sm_mapping.csv)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import SUB, write_csv

MAP = {
    "crossref": [
        ("work_type", "type", 1.0), ("title_text", "title", 1.0),
        ("contributor_names", "authors", 1.0),
        ("issued_year", "publication_year", 1.0),
        ("container_title", "journal", 1.0),
        ("volume_id", "volume", 1.0), ("issue_id", "issue", 1.0),
        ("page_first", "first_page", 1.0), ("page_last", "last_page", 1.0),
        ("reference_total", "referenced_works_count", 1.0),
        ("cited_total", "cited_by_count", 1.0),
    ],
    "dblp": [
        ("entry_type", "type", 1.0), ("publication_title", "title", 1.0),
        ("author_list", "authors", 1.0), ("pub_year", "publication_year", 1.0),
        ("venue_name", "journal", 1.0), ("volume_no", "volume", 1.0),
        ("issue_no", "issue", 1.0), ("page_start", "first_page", 1.0),
        ("page_finish", "last_page", 1.0),
    ],
    "open_alex": [
        ("work_kind", "type", 1.0), ("display_title", "title", 1.0),
        ("authors_list", "authors", 1.0),
        ("year_published", "publication_year", 1.0),
        ("source_name", "journal", 1.0), ("volume_tag", "volume", 1.0),
        ("issue_tag", "issue", 1.0), ("start_page", "first_page", 1.0),
        ("end_page", "last_page", 1.0),
        ("refs_count", "referenced_works_count", 1.0),
        ("citations_count", "cited_by_count", 1.0),
    ],
}

def main():
    rows = []
    for src, cols in MAP.items():
        for scol, tcol, score in cols:
            rows.append([src, scol, "paper", tcol, score])
    write_csv(os.path.join(SUB, "sm_mapping.csv"),
              ["source_dataset", "source_column", "target_dataset",
               "target_column", "score"], rows)

if __name__ == "__main__":
    main()
