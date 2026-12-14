"""Per-domain entity definitions, part of the task.

What counts as one entity is task specification a person would hand over with the problem. The definition is
stated in the task brief (BRIEF) and in the labeling teacher's prompt (LABELING), and it says only what the unit of
identity is: nothing about how records are to be compared (no tolerances, no name-variant examples). A domain
without a definition cannot build a workspace.
"""

from __future__ import annotations

import hashlib

ENTITY_DEFINITION_VERSION = 1

BRIEF: dict[str, str] = {
    "games": (
        "One entity is one video game on one specific platform. The same "
        "game released on another platform is a different entity."),
    "music": (
        "One entity is one specific release of an album, EP, or single: a "
        "particular issue of that title, not the recording or the album in "
        "general. Different issues of the same title by the same artist are "
        "different entities."),
    "companies": (
        "One entity is one company that is listed or reported in its own "
        "right. Members of the same corporate group that are listed "
        "separately are separate entities, and a part of a company — a "
        "subsidiary, regional arm, division, or brand — is not the company "
        "itself."),
    "products": (
        "One entity is one specific product configuration as its "
        "manufacturer sells it, not a product family and not a single "
        "seller's offer. Every offer of that configuration belongs to one "
        "entity; a variant with a different specification is a different "
        "entity."),
    "papers": (
        "One entity is one scholarly publication: a paper as it appeared in "
        "one venue on one occasion. Records from different libraries that "
        "describe that same publication are one entity. A paper published "
        "again elsewhere, for example a conference paper and its later "
        "journal version, is a separate publication and therefore a "
        "separate entity."),
}

LABELING: dict[str, str] = {
    "games": (
        "Two records describe the same entity only if they refer to the "
        "same video game on the same platform."),
    "music": (
        "Two records describe the same entity only if they refer to the "
        "same specific issue of the same title by the same artist."),
    "companies": (
        "Two records describe the same entity only if they refer to the "
        "same individually listed company, not to a group member, part, "
        "subsidiary, or brand of it."),
    "products": (
        "Two records describe the same entity only if they are offers of "
        "the same product configuration as sold by its manufacturer."),
    "papers": (
        "Two records describe the same entity only if they refer to the "
        "same publication of a paper, as it appeared in one venue on one "
        "occasion; a paper published again elsewhere, such as a conference "
        "paper and its later journal version, is a separate publication."),
}


def brief_text(domain: str) -> str:
    """The task-brief paragraph for a domain. KeyError for an unknown
    domain: a task without a definition must not build."""
    return BRIEF[str(domain).lower()]


def labeling_text(domain: str) -> str:
    """The one-sentence form for the teacher prompts."""
    return LABELING[str(domain).lower()]


def definition_sha256(domain: str) -> str:
    """Stamp for manifests: which exact texts a run ran under."""
    payload = f"{ENTITY_DEFINITION_VERSION}\n{brief_text(domain)}\n{labeling_text(domain)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
