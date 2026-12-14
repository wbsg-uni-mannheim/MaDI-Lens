"""Step 1: load sources, normalise to target schema, write
submission/normalization/<source>.csv and a pickled record list for later
stages."""
import json, os, pickle, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (WS, DATA, SUB, CACHE, TARGET_ATTRS, load_source,
                    write_csv, norm_type, clean_name, clean_year, clean_count,
                    clean_page, fold, title_tokens, strip_trailing_dot, clean_title)

SOURCES = ["crossref", "dblp", "open_alex"]

def norm_authors(lst):
    if not lst:
        return []
    return [clean_name(a) for a in lst if a and clean_name(a)]

def normalize(name, recs):
    out = []
    for r in recs:
        rid = r["id"]
        if name == "crossref":
            row = {
                "type": norm_type("crossref", r.get("work_type")),
                "title": clean_title(r.get("title_text")),
                "authors": norm_authors(r.get("contributor_names")),
                "publication_year": clean_year(r.get("issued_year")),
                "journal": (r.get("container_title") or "").strip(),
                "volume": (str(r.get("volume_id") or "").strip()
                           if r.get("volume_id") is not None else ""),
                "issue": (str(r.get("issue_id") or "").strip()
                          if r.get("issue_id") is not None else ""),
                "first_page": clean_page(r.get("page_first")),
                "last_page": clean_page(r.get("page_last")),
                "referenced_works_count": clean_count(r.get("reference_total")),
                "cited_by_count": clean_count(r.get("cited_total")),
            }
        elif name == "dblp":
            row = {
                "type": norm_type("dblp", r.get("entry_type")),
                "title": clean_title(strip_trailing_dot(r.get("publication_title") or "")),
                "authors": norm_authors(r.get("author_list")),
                "publication_year": clean_year(r.get("pub_year")),
                "journal": (r.get("venue_name") or "").strip(),
                "volume": (str(r.get("volume_no") or "").strip()
                           if r.get("volume_no") is not None else ""),
                "issue": (str(r.get("issue_no") or "").strip()
                          if r.get("issue_no") is not None else ""),
                "first_page": clean_page(r.get("page_start")),
                "last_page": clean_page(r.get("page_finish")),
                "referenced_works_count": None,
                "cited_by_count": None,
            }
        else:  # open_alex
            row = {
                "type": norm_type("open_alex", r.get("work_kind")),
                "title": clean_title(r.get("display_title")),
                "authors": norm_authors(r.get("authors_list")),
                "publication_year": clean_year(r.get("year_published")),
                "journal": (r.get("source_name") or "").strip(),
                "volume": (str(r.get("volume_tag") or "").strip()
                           if r.get("volume_tag") is not None else ""),
                "issue": (str(r.get("issue_tag") or "").strip()
                          if r.get("issue_tag") is not None else ""),
                "first_page": clean_page(r.get("start_page")),
                "last_page": clean_page(r.get("end_page")),
                "referenced_works_count": clean_count(r.get("refs_count")),
                "cited_by_count": clean_count(r.get("citations_count")),
            }
        row["record_id"] = rid
        row["source"] = name
        row["_ttoks"] = title_tokens(row["title"])
        row["_fold"] = fold(row["title"])
        out.append(row)
    return out

def main():
    all_recs = []
    for name in SOURCES:
        recs = load_source(name)
        norm = normalize(name, recs)
        print(f"{name}: {len(norm)} records", flush=True)
        rows = []
        for r in norm:
            rows.append([
                r["record_id"], r["type"], r["title"],
                json.dumps(r["authors"], ensure_ascii=False),
                r["publication_year"] if r["publication_year"] is not None else "",
                r["journal"], r["volume"], r["issue"], r["first_page"],
                r["last_page"],
                r["referenced_works_count"] if r["referenced_works_count"] is not None else "",
                r["cited_by_count"] if r["cited_by_count"] is not None else "",
            ])
        write_csv(os.path.join(SUB, "normalization", name + ".csv"),
                  ["record_id"] + TARGET_ATTRS, rows)
        all_recs.extend(norm)
    with open(os.path.join(CACHE, "records.pkl"), "wb") as f:
        pickle.dump(all_recs, f)
    print("total", len(all_recs))

if __name__ == "__main__":
    main()
