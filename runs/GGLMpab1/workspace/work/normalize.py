#!/usr/bin/env python
"""Stage 1-2: schema matching (sm_mapping.csv) + normalization."""
import csv, json, os, re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TASK = os.path.join(ROOT, "task", "input", "data")
SUB = os.path.join(ROOT, "submission")

ATTRS = ["type", "title", "authors", "publication_year", "journal", "volume",
         "issue", "first_page", "last_page", "referenced_works_count",
         "cited_by_count"]

TYPE_MAP = {
    "article": "article", "journal-article": "article", "proceedings-article": "inproceedings",
    "inproceedings": "inproceedings", "proceedings-article": "inproceedings",
    "paper-conference": "inproceedings", "conference-paper": "inproceedings",
    "incollection": "incollection", "book-chapter": "book-chapter",
    "chapter": "book-chapter", "posted-content": "posted-content",
    "review": "review", "review-article": "review",
    "editorial": "editorial", "letter": "letter",
    "preprint": "preprint", "erratum": "erratum", "paratext": "paratext",
    "note": "editorial",
}
# OpenAlex kinds that don't exist in the target enum drop out (-> empty).
COUNT_KEYS = {}  # not needed


def clean_str(v):
    if v is None:
        return ""
    s = str(v).strip()
    if s.lower() in {"none", "null", "n/a", "na"}:
        return ""
    return s


def norm_authors(lst):
    out = []
    for a in lst or []:
        a = clean_str(a)
        if a:
            out.append(a)
    return out


def load(src):
    rows = []
    with open(os.path.join(TASK, src + ".jsonl")) as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def map_type(v):
    v = clean_str(v).lower()
    return TYPE_MAP.get(v, "")


def write_norm(source, rows, fn):
    os.makedirs(os.path.join(SUB, "normalization"), exist_ok=True)
    out = os.path.join(SUB, "normalization", source + ".csv")
    tmp = out + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["record_id"] + ATTRS)
        for r in rows:
            vals = fn(r)
            w.writerow([r["id"]] + [vals[a] for a in ATTRS])
    os.rename(tmp, out)


def norm_crossref(r):
    return {
        "type": map_type(r.get("work_type")),
        "title": clean_str(r.get("title_text")),
        "authors": json.dumps(norm_authors(r.get("contributor_names")), ensure_ascii=False),
        "publication_year": r.get("issued_year") if r.get("issued_year") is not None else "",
        "journal": clean_str(r.get("container_title")) or clean_str(r.get("publisher_name")),
        "volume": clean_str(r.get("volume_id")),
        "issue": clean_str(r.get("issue_id")),
        "first_page": clean_str(r.get("page_first")),
        "last_page": clean_str(r.get("page_last")),
        "referenced_works_count": r.get("reference_total") if r.get("reference_total") is not None else "",
        "cited_by_count": r.get("cited_total") if r.get("cited_total") is not None else "",
    }


def norm_dblp(r):
    return {
        "type": map_type(r.get("entry_type")),
        "title": clean_str(r.get("publication_title")),
        "authors": json.dumps(norm_authors(r.get("author_list")), ensure_ascii=False),
        "publication_year": r.get("pub_year") if r.get("pub_year") is not None else "",
        "journal": clean_str(r.get("venue_name")),
        "volume": clean_str(r.get("volume_no")),
        "issue": clean_str(r.get("issue_no")),
        "first_page": clean_str(r.get("page_start")),
        "last_page": clean_str(r.get("page_finish")),
        "referenced_works_count": "",
        "cited_by_count": "",
    }


def norm_openalex(r):
    return {
        "type": map_type(r.get("work_kind")),
        "title": clean_str(r.get("display_title")),
        "authors": json.dumps(norm_authors(r.get("authors_list")), ensure_ascii=False),
        "publication_year": r.get("year_published") if r.get("year_published") is not None else "",
        "journal": clean_str(r.get("source_name")),
        "volume": clean_str(r.get("volume_tag")),
        "issue": clean_str(r.get("issue_tag")),
        "first_page": clean_str(r.get("start_page")),
        "last_page": clean_str(r.get("end_page")),
        "referenced_works_count": r.get("refs_count") if r.get("refs_count") is not None else "",
        "cited_by_count": r.get("citations_count") if r.get("citations_count") is not None else "",
    }


SOURCES = {
    "crossref": norm_crossref,
    "dblp": norm_dblp,
    "open_alex": norm_openalex,
}


def main():
    for src, fn in SOURCES.items():
        rows = load(src)
        write_norm(src, rows, fn)
        print(src, len(rows))

    # sm_mapping.csv
    mapping = [
        ("crossref", "work_type", "type", 1.0),
        ("crossref", "title_text", "title", 1.0),
        ("crossref", "contributor_names", "authors", 1.0),
        ("crossref", "issued_year", "publication_year", 1.0),
        ("crossref", "container_title", "journal", 1.0),
        ("crossref", "publisher_name", "journal", 0.5),
        ("crossref", "volume_id", "volume", 1.0),
        ("crossref", "issue_id", "issue", 1.0),
        ("crossref", "page_first", "first_page", 1.0),
        ("crossref", "page_last", "last_page", 1.0),
        ("crossref", "reference_total", "referenced_works_count", 1.0),
        ("crossref", "cited_total", "cited_by_count", 1.0),
        ("dblp", "entry_type", "type", 1.0),
        ("dblp", "publication_title", "title", 1.0),
        ("dblp", "author_list", "authors", 1.0),
        ("dblp", "pub_year", "publication_year", 1.0),
        ("dblp", "venue_name", "journal", 1.0),
        ("dblp", "volume_no", "volume", 1.0),
        ("dblp", "issue_no", "issue", 1.0),
        ("dblp", "page_start", "first_page", 1.0),
        ("dblp", "page_finish", "last_page", 1.0),
        ("open_alex", "work_kind", "type", 1.0),
        ("open_alex", "display_title", "title", 1.0),
        ("open_alex", "authors_list", "authors", 1.0),
        ("open_alex", "year_published", "publication_year", 1.0),
        ("open_alex", "source_name", "journal", 1.0),
        ("open_alex", "volume_tag", "volume", 1.0),
        ("open_alex", "issue_tag", "issue", 1.0),
        ("open_alex", "start_page", "first_page", 1.0),
        ("open_alex", "end_page", "last_page", 1.0),
        ("open_alex", "refs_count", "referenced_works_count", 1.0),
        ("open_alex", "citations_count", "cited_by_count", 1.0),
    ]
    os.makedirs(SUB, exist_ok=True)
    out = os.path.join(SUB, "sm_mapping.csv")
    tmp = out + ".tmp"
    with open(tmp, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source_dataset", "source_column", "target_dataset", "target_column", "score"])
        for s, c, t, sc in mapping:
            w.writerow([s, c, "scholarly_paper", t, sc])
    os.rename(tmp, out)
    print("sm_mapping done")


if __name__ == "__main__":
    main()
