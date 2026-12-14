---
name: entity-matching
kind: knowledge
description: Decide record identity with similarity evidence and trained matchers, using your own labels from the labeling service.
---

# Entity matching with labels and trained matchers

Read the task's entity definition. Separate identifiers and discriminative
specifications from generic description text. Two records describing neighboring
variants are not identical merely because their titles are highly similar.

Compute interpretable evidence: normalized exact identifiers, token similarities,
edit distances, numeric differences with domain-appropriate tolerances and
category compatibility. Missing values are unknown, not matches. Avoid counting
several derived versions of one field as independent evidence.

With labels, a trained matcher usually beats hand-set thresholds. Request labels
early for every source pair you match (skill `request-em-labels`), split them
into disjoint train and validation sets, and train on the train split only.
Classifiers over the similarity features (logistic regression, random forests,
gradient boosting) are a strong first step. A fine-tuned language-model matcher
can add more when you have enough labels and a GPU. Choose the matcher and its
threshold on the validation split, never on training pairs.

The teacher's labels are LLM judgments on pairs the labeler's own blocking
surfaced, not independent ground truth. Treat validation recall as optimistic,
and inspect pairs where your matcher and the teacher disagree before trusting
either.

Inspect score distributions, ambiguous alternatives, high-similarity rejected
pairs and low-evidence accepted pairs. Refine for a documented failure pattern,
not to guarantee a predetermined cluster count. Pass scored decisions to
clustering and assess downstream contradictions before accepting a revision.
Record which model, features and threshold produced the saved correspondences.
