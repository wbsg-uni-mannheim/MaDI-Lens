# The annotation schema

The annotation schema defines 125 data integration techniques for the six integration tasks below. The coders assign
one of them to each functional unit of a pipeline. A technique has a name and a definition, names libraries that
implement it, and draws the boundary to neighboring techniques. Its number is the one the annotations use (`family`
in `annotations/votes/`). References such as R2 or E1 point to the rules in
[`classification_rules.md`](classification_rules.md).

## Schema matching (19 techniques)

- **1.1 Mapping table:** each correspondence is listed by column name or position, e.g. a rename dictionary, a mapping file or a column map in a configuration file.

- **1.2 Mapping rules:** fixed conditions pick the source column of a target attribute, e.g. the same name or position as the attribute in the target schema, a keyword or pattern in the column name (every column whose name contains 'price') or a test on the values (the column whose values parse as dates). A typed copy of the target schema's attribute order, paired by position with each source's columns, is such a rule, with the copy as its parameter (R7). Scoring names or values by a similarity measure is 1.3 or 1.4.

- **1.3 Name-based schema matching (PyDI's label-based matching; similarity of column names):** compares the names (labels) of source and target columns with a string similarity measure (e.g. token Jaccard, Levenshtein, Jaro-Winkler) or a ready-made synonym dictionary (e.g. WordNet), and keeps the pairs above a threshold; fast and accurate when the names are meaningful (PyDI LabelBasedSchemaMatcher; textdistance, rapidfuzz).

- **1.4 Instance-based schema matching (similarity of column values):** compares the values of source and target columns instead of their names. Each column becomes a vector of its values (term frequencies, TF-IDF or binary occurrence), and the pairs whose vectors or value distributions are similar enough (cosine, Jaccard, containment, the earth mover's distance) are kept; suited when names are ambiguous (PyDI InstanceBasedSchemaMatcher).

- **1.5 Structure-based schema matching:** compares where columns sit in the schema structure (parent elements, neighbours, paths in nested JSON or XML sources) and passes similarity on between neighbouring elements, also in rounds along weights the schemas fix, from a name similarity that seeds the rounds (similarity flooding, R2). The seed, the cut and a one-to-one choice are part of the step (R1).

- **1.6 Constraint-based schema matching (types, keys and value ranges):** columns are compared by data type, key or uniqueness, value ranges and lengths, and the pairs that fit are kept or scored. A fixed condition written for one target attribute, or for a few that the code lists, is 1.2, also where it tests the values' type (the column whose values parse as dates); one comparison that the code runs for all attributes alike stays here, also where it reads the target's data types from a typed copy of the schema (R7).

- **1.7 Duplicate-based schema matching (records known to match):** takes record pairs known to describe the same entity in two sources (judged or the pipeline's own) and pairs the columns whose values agree on these records; values are compared exactly, after normalization or fuzzily, and counted as votes (PyDI DuplicateBasedSchemaMatcher). The matches only line up the values, so nothing is learned (R2); a model trained on column pairs that these votes labelled is 2.1 (R4).

- **1.8 Ensemble of non-learning matchers:** several matchers on names, values or structure score or decide each column pair, and a fixed rule (average, maximum, preset weights, majority vote) combines them before the correspondences are chosen (e.g. COMA). With a model among them it is 2.4 (R1).

- **2.1 Self-supervised and weakly supervised schema matching (model trained on column pairs nobody judged):** a model, e.g. a column encoder or a classifier, is trained on the task's tables without labelled correspondences: on column pairs that only a rule labelled (weak supervision), on its own predictions (self-training), or by contrastive learning on augmented columns, where two samples of one column count as a match (R4). Used as is, an encoder is 2.3.

- **2.2 Statistical schema matching (holistic matching):** a statistical model of how attribute names occur together across many source schemas is estimated without labels, and it matches the attributes it takes as synonyms (e.g. MGS).

- **2.3 Embedding-based schema matching:** a pre-trained embedding model encodes each column's name and sample values as a vector, and each column gets the target attribute with the most similar vector (e.g. cosine), usually only above a threshold. This catches synonyms that string similarity misses, such as author and writer (sentence-transformers, OpenAI embeddings).

- **2.4 Ensemble with at least one model:** several matchers, at least one a model (embeddings, an LLM, a decision model, a model fitted without labels), none supervised, score or decide each column pair, and a fixed rule (average, maximum, preset weights, majority vote) combines them before the correspondences are chosen. Other members may compare names, values or the schema structure. Without a model it is 1.8.

- **2.5 LLM-based schema matching, zero-shot:** the pipeline prompts a generative LLM (e.g. GPT, Qwen) with the source columns (names, types, sample values), the source metadata if given and the target schema (names, types, descriptions). The LLM proposes the correspondences or picks them from candidates (PyDI LLMBasedSchemaMatcher; Magneto's LLM reranker).

- **2.6 Decision-model-based schema matching (LLM-based model that returns a probability per answer option), zero-shot:** a decision model (e.g. TypeSafe's Jev, Perplexity Decider) answers a yes/no question per column pair, or a choice question per source column whose options are the target attributes plus 'none', and the pipeline keeps the pairs whose probability passes a threshold, or the most probable option.

- **3.1 Machine-learning-based schema matching (classifier trained on labelled column pairs):** a classifier such as logistic regression, a random forest or gradient boosting learns from labelled column pairs (correspondence or not) how to combine similarities of names, values and types, or the scores of matchers without labelled data, and decides on new pairs.

- **3.2 PLM-based schema matching (fine-tuned pre-trained language model such as BERT):** a pre-trained language model such as BERT, RoBERTa or T5 is fine-tuned on labelled column pairs, e.g. as a binary classifier (correspondence or not), and then scores new pairs. A published checkpoint used as is stays here (R5).

- **3.3 Ensemble with at least one supervised matcher:** several matchers are combined into one decision by a fixed rule or by a meta-learner trained on their scores. A single classifier over the scores of matchers without labelled data only is 3.1.

- **3.4 LLM-based schema matching with labelled correspondences:** a generative LLM decides as in 2.5, but labelled correspondences reach it through its prompt (3.4.1) or through fine-tuning (3.4.2).

  - **3.4.1 LLM prompted with labelled correspondences (few- or many-shot):** the prompt holds labelled correspondences as examples (a fixed set, or retrieved for each source column) or rules derived from them.

  - **3.4.2 LLM fine-tuned on labelled correspondences (also a published one used as is):** a generative LLM such as GPT or Llama, fine-tuned on labelled correspondences of this or similar tasks, proposes or scores the correspondences.

- **3.5 Decision-model-based schema matching with labelled correspondences:** a decision model is used as in 2.6, but labelled correspondences reach it through its request (3.5.1) or through fine-tuning (3.5.2).

  - **3.5.1 Decision model prompted with labelled correspondences (few- or many-shot):** the request holds labelled correspondences as examples (a fixed set, or retrieved for each source column) or rules derived from them (e.g. by an LLM).

  - **3.5.2 Decision model fine-tuned on labelled correspondences (also a published one used as is):** a decision model, fine-tuned on labelled correspondences of this or similar tasks, answers the questions of 2.6.

## Value normalization (27 techniques)

- **1.1 Text normalization:** rules clean strings. They remove HTML and other markup, repair broken characters (mojibake), normalize Unicode, case, punctuation and whitespace, cut bracketed content, prefixes, suffixes or listed words, change the word order of a name ('Garnier, Laurent' becomes 'Laurent Garnier'), and turn null markers such as 'n/a' into empty values (e.g. PyDI's TextNormalizer, WebTableNormalizer, BracketContentHandler, NullValueHandler; ftfy, unidecode).

- **1.2 Type parsing and conversion (numbers, dates, booleans, lists, URLs, coordinates):** each string is read as a typed value and written in the target schema's notation, e.g. numbers with any decimal or thousands separator, currency sign or exponent, dates in any format (also reduced to their year, or completed with a filler where the day or month is missing), yes/no words, lists split at their separators, URLs and geographic coordinates (e.g. PyDI's NumericParser with Babel, DateNormalizer, BooleanParser, LinkNormalizer, CoordinateParser, TypeConverter; dateutil). Emptying a value that does not parse is part of this step (N3). A step that, stripping spaces aside, does nothing but test the form of each value (by a pattern, a string test or a cast) and empty the values that fail is 1.9 where it writes back the string it tested (a value that fails the cast counts as one that breaks a pattern), and 1.2 where it writes what the cast or parser returned, also as a string and also where that equals its input.

- **1.3 Unit of measurement conversion:** factor tables and formulas read a quantity with its unit, written or only implied by the value's size, and write it in the target unit (length, weight, temperature, duration, data size, money at an exchange rate), so that '5 km' becomes 5000 m (e.g. PyDI's normalize_quantity, convert_units, normalize_to_base; pint).

- **1.4 Scale conversion (million, billion, MEUR, percent):** a number is written in the scale the target schema wants, whether its own scale is written (a modifier such as 'million', 'M' or '%') or only implied by the data source or the value's size, so that '5.2 million' becomes 5200000, 5200000 becomes 5.2 where the target counts in millions, and '50%' becomes 0.5 (e.g. PyDI's expand_scale and parse_scaled_number, and its spec option convert_percentage).

- **1.5 Country, currency and language code normalization:** tables or code lists map names, symbols and codes of countries, currencies and languages (alpha-2, alpha-3, numeric, variant names) onto one standard form, an ISO 3166, ISO 4217 or ISO 639 code or the standard name, so that e.g. '$' becomes 'USD' (e.g. PyDI's normalize_country, normalize_currency, normalize_language; pycountry). Changing the case of a code, cutting it to a fixed length or testing it against a pattern or a list of valid codes maps nothing. In a step with a table or code list that maps, such rules belong to it as far as they prepare its lookup or decide the values it does not map (R1, N3); in a step without one, a change of case or a cut is 1.1, and a step that empties what the pattern or the list rejects is 1.9, also where it first changes the case or cuts (N3).

- **1.6 Alias and taxonomy mapping:** a table or keyword rules map values of the attribute (aliases, abbreviations, spelling variants, codes), whole or part by part, onto one canonical name, onto a term of a taxonomy given with the task (also its broader term) or onto a value the target schema allows. Part by part, rules expand an abbreviation or complete a name inside a value, or build the canonical name or term from parts read out of it. A rule that finds inside a longer value of the attribute a term that its list or pattern names and returns it alone maps too ('gddr 6 sdram' becomes 'GDDR6'). A rule or table row that leaves no part of the value out and only changes case, accents, spacing or punctuation or the word order of a name maps nothing, also where it rewrites the whole value or builds it from parts that a pattern reads out ('super' written 'SUPER', 'wifi' written 'Wi-Fi'). Such rows and rules, and other cleanup beside mapping rules in one function or table (case, spacing, symbols, cut prefixes, cut words), belong to their step (R1), and a typed value (a number, a date) written in the target notation stays 1.2. A step without a rule or row that maps is 1.1 where its rules only cut parts off the value (see 1.7) or change its case, accents, spacing, punctuation or word order, and 1.9 where it keeps the values, or the elements of a list value, that are on a list of allowed values or taxonomy terms (also after a fold of case or punctuation, in the list's spelling) and empties the rest (N3). The table can also be a library's alias list or a knowledge base the code queries by identifier or exact label (e.g. Wikidata). Countries, currencies and languages are 1.5, and values taken from another attribute are 1.7.

- **1.7 Information extraction via regex or Python functions:** patterns or functions take an attribute's value from another attribute or from free text of the record, e.g. the brand or the capacity from a product title, or a category that keywords in the title imply (e.g. PyDI's RegexExtractor and CodeExtractor, and its built-in rule sets for identifiers, contact data, money, dates, places, measurements and products). Copying the value from another record with the same key counts here too. Cutting a part off the attribute's own value and keeping the rest is 1.1 (1.2 where the part kept is a number or a date, also its year; 1.6 where the part kept is a term that the rule's list or pattern names), also where another attribute or a separator tells which part (the artist's name before a title); filling another attribute with the cut part is a 1.7 step of its own.

- **1.8 Number validation (phone, IBAN, VAT, ISBN):** a standard number such as an ISBN, EAN or IBAN is checked by its syntax and check digit, a phone number by its syntax or its country's numbering plan and an e-mail address by its syntax; valid ones are written in their standard format, such as E.164 for phone numbers, and invalid ones are set to empty (e.g. PyDI's normalize_stdnum, format_phone and normalize_email, built on python-stdnum, phonenumbers and email-validator). Emptying by a pattern alone is 1.9.

- **1.9 Data quality validation (ranges, patterns, allowed values):** values that parse but break a range (written, or computed from the column, e.g. beyond three standard deviations), a pattern, the allowed values or a consistency rule are set to empty, e.g. a negative price or a year in the future (N3).

- **1.10 Per-record value overrides (keyed by record id):** the normalized value of single records is set by their record id rather than by their raw value, e.g. a table of corrections that the pipeline applies to the records it names.

- **1.11 Aggregation (sum, count, maximum, minimum):** a written function computes the value from several values of one record, e.g. the number of authors in a list, the total duration from the track durations or the later of two dates (pandas' sum, max, min, len). Taking a value as it stands from another attribute or a text is 1.7, combining several records' values fusion (D6).

- **1.12 Clustering-based normalization of spelling variants:** the method groups the variants of one value in a column, by key collision (the same fingerprint, e.g. lowercased without punctuation), by string similarity or by records known to match, judged or the pipeline's own (a dictionary counted from them, D6), and replaces each group with one representative, usually its most frequent spelling (e.g. OpenRefine clustering).

- **1.13 String-similarity-based normalization to a vocabulary:** each value is replaced by the most similar entry of a given list if a string similarity such as Levenshtein or Jaro-Winkler exceeds a threshold (e.g. difflib, rapidfuzz). The list can be a taxonomy, a code list or the keys or canonical values of a lookup table (1.6), e.g. in a fallback after an exact lookup.

- **1.14 Profile-based normalization (a column's profile decides how its values are read or written):** the method profiles each column (type, units, scale modifiers, locale, value patterns; PyDI's data profiling with automatic type and pattern detection). For example, the most common unit becomes the target unit (as in PyDI's NormalizationSpec.from_profile), and converting the values to it is part of the same step.

- **1.15 Ensemble of non-learning normalizers:** normalizers of different families, none of them a model, each decide the same value, and a fixed rule combines them (agreement, a vote), e.g. a value is replaced only when a lookup table and a string-similarity match agree. With a model among them it is 2.4 (R1). A preset order is no ensemble: a normalizer that fills the values another left open (R1), or overrides some of its values, is a step of its own.

- **2.1 Self-supervised and weakly supervised normalization (model trained on value pairs nobody judged):** a model is trained without labelled values: on raw → normalized pairs that only a rule produced (weak supervision), on its own predictions (self-training), or on synthetic pairs, e.g. clean values damaged on purpose so that it learns to undo the damage (R4). Used as is, a pre-trained model is 2.3, 2.5 or 2.6.

- **2.2 Outlier detection by a fitted model:** a model of a column's values (a Gaussian mixture model, an isolation forest) is fitted without labels, and the values it flags are set to empty (e.g. dBoost). A range computed from the column in one pass (e.g. the mean plus or minus three standard deviations) is 1.9.

- **2.3 Embedding-based normalization to a vocabulary:** a pre-trained embedding model (e.g. sentence-transformers, OpenAI embeddings) embeds each value and each vocabulary term, and each value is replaced by the term with the most similar embedding, usually only above a threshold. The vocabulary can be any list named in 1.13.

- **2.4 Ensemble with at least one model:** normalizers of different families, at least one a model (embeddings, an LLM, a decision model, a model fitted without labels) and none supervised, each decide a value, and a fixed rule (agreement, a vote) combines them, e.g. a value is replaced only when an LLM and a fuzzy vocabulary match agree. Without a model it is 1.15.

- **2.5 LLM-based normalization and information extraction, zero-shot:** the pipeline prompts an LLM with the values and the target form (instructions, the target schema, a vocabulary). The LLM returns the normalized value, a taxonomy term (taxonomy mapping, e.g. PyDI's TaxonomyMapper) or a value extracted from free text (information extraction via LLMs, e.g. PyDI's LLMExtractor without few-shot examples or with only a format example (R4)).

- **2.6 Decision-model-based normalization (LLM-based model that returns a probability per answer option), zero-shot:** for each value a decision model (e.g. TypeSafe's Jev, Perplexity Decider) scores the options given in the request, e.g. a vocabulary term, 'keep the value' or a reading of the value (day-first date, unit of a bare number), and the code writes the most probable option, usually only if its probability passes a threshold.

- **3.1 Duplicate-based transformation learning (records judged to match):** the values of records judged to describe the same entity show which differing values are variants of one value. The method learns transformations from these pairs, usually only those that recur in many of them, and applies them to all values of the attribute. A dictionary counted from such pairs is 1.12, and transformations learned from the pipeline's own matches are 2.1 (R4).

- **3.2 Machine-learning-based normalization (trained classifier or sequence tagger):** a model trained on labelled values, such as logistic regression, a hidden Markov model or a CRF, assigns each value a vocabulary term or category, or, trained on pairs of values judged to be one value or not, decides which variants of a column are one value. Or it tags each token with its role (e.g. street, house number) to rebuild the value in the target form.

- **3.3 PLM-based normalization (fine-tuned pre-trained language model such as BERT):** a pre-trained language model such as BERT, RoBERTa or T5, fine-tuned on labelled raw → normalized pairs, maps each value to a vocabulary term or rewrites it into the target form. A published checkpoint used as is stays here (R5).

- **3.4 Programming-by-example normalization:** from a few labelled raw → normalized examples, the method synthesizes a transformation program (a sequence of string operations such as split, substring and concatenate) and applies it to all values. An LLM that writes the program from such examples is 3.5.1 (R3).

- **3.5 LLM-based normalization and information extraction with labelled examples:** an LLM normalizes or extracts each value as in 2.5, but labelled raw → normalized pairs reach it through its prompt (3.5.1) or through fine-tuning (3.5.2).

  - **3.5.1 LLM prompted with labelled examples (few- or many-shot):** the prompt holds labelled raw → normalized pairs (the same for all values or retrieved for each value) or rules derived from them, e.g. PyDI's LLMExtractor with such pairs as few-shot examples.

  - **3.5.2 LLM fine-tuned on labelled examples (also a published one used as is):** an LLM such as GPT or Llama, fine-tuned on labelled raw → normalized or text → value pairs of this or similar tasks, normalizes or extracts each value.

- **3.6 Decision-model-based normalization with labelled examples:** a decision model is used as in 2.6, but labelled raw → normalized pairs reach it through its request (3.6.1) or through fine-tuning (3.6.2).

  - **3.6.1 Decision model prompted with labelled examples (few- or many-shot):** the request holds labelled raw → normalized pairs (the same for all values or retrieved for each value) or rules derived from them.

  - **3.6.2 Decision model fine-tuned on labelled examples (also a published one used as is):** a decision model, fine-tuned on labelled raw → normalized pairs of this or similar tasks, scores the options of 2.6 for each value.

## Blocking (24 techniques)

- **1.1 No blocking (all record pairs):** every pair of records from two sources is a candidate, so nothing is ruled out and the matcher sees the full Cartesian product (PyDI's NoBlocker, recordlinkage's Full). As soon as a step narrows the pairs, that step takes its own family.

- **1.2 Key-based blocking (standard blocking, equal keys):** a key function gives each record one key or a few alternatives, and records with equal keys are candidates. The key can be an attribute value, a prefix, one token, an identifier, a phonetic code (Soundex), initials, an alias, a link to another record's id or a composite of attributes (PyDI's StandardBlocker; recordlinkage, Splink's block_on). A key function that keeps one part of a value, or a few, picked by position or as the longest (a prefix, the first token, the two longest tokens), stays here. Cutting a value into many keys is 1.4.

- **1.3 Sorted-neighbourhood blocking (sliding window over a sorted key):** records of both sources are sorted by one key, and records within a window are candidates (PyDI's SortedNeighbourhoodBlocker; recordlinkage). It tolerates typos and small variations in the key, and the window size trades recall against the number of pairs. Sorted Blocks (key-prefix blocks, overlapping by a fixed window) and computed windows (adaptive sorted neighbourhood; Duplicate Count Strategy, B6) count too.

- **1.4 Token-based blocking (shared tokens, n-grams or extracted codes):** each value is cut into many keys. Records sharing at least one are candidates. Keys can be words of one attribute (schema-aware), of all attributes (schema-agnostic) or of an attribute cluster (attribute-clustering blocking), word n-grams or pairs, character n-grams (q-gram blocking), suffixes (suffix-array blocking), list elements or codes a written pattern picks (PyDI's TokenBlocker; pyJedAI). Counting two shared tokens is 1.6.

- **1.5 Rule-based candidate filtering (written tests on pairs or records):** written tests remove other steps' candidate pairs, or flagged records before any pass (Magellan's RuleBasedBlocker, BlackBoxBlocker). Several tests in one condition stay here, also on similarities, as does a vote of passes, none of them a model (R1); several similarities before one cut, none of them a model, are one similarity and keep its family (1.6, with a k 1.7; B5). One similarity threshold is 1.6, an equal key beside it 1.2 (B5). Tests inside the matcher or on accepted pairs are entity matching (B2).

- **1.6 Similarity-join blocking (similarity or token overlap above a threshold):** pairs whose similarity (Jaccard, Dice, cosine, edit distance, rapidfuzz ratios) reaches a threshold are candidates, over all pairs or on another step's pairs. The literature also says filtering, ε-join or range join. A minimum of two shared tokens is an overlap threshold, also with a written exception (py_stringsimjoin, Magellan's OverlapBlocker). A k per record is 1.7, several written tests 1.5.

- **1.7 Top-k similarity blocking (TF-IDF, BM25 nearest neighbours):** each record keeps its k most similar records, usually of the other source, scored by TF-IDF cosine, BM25 or a string similarity over words or character n-grams, with or without a minimum similarity. The literature also says kNN-join or sparse retrieval (scikit-learn, bm25s, rank_bm25, Sparkly). Without a k it is 1.6, and over embedding vectors it is 2.3.

- **1.8 LSH-based blocking (locality-sensitive hashing, e.g. MinHash):** hash functions give similar records the same hash value with high probability, and records that share a value are candidates. The number of hash functions and how they are grouped (bands, tables) set how similar two records must be, so they work like a threshold (datasketch, JedAI). Plain keys that approximate no similarity are 1.2 or 1.4, and LSH over embeddings is 2.3.

- **1.9 Canopy clustering (overlapping clusters by two similarity thresholds):** a seed record takes all records within a loose threshold of a cheap similarity (e.g. TF-IDF cosine) into its overlapping canopy, and those within a tight threshold stop being seeds. Records that share a canopy are candidates. Clusters fitted to the records, e.g. by k-means, are 2.2.

- **1.10 Block cleaning (removing big blocks or a record's place in them):** block processing that reads finished blocks. Block purging drops blocks above a computed size, and block filtering keeps each record only in a share of its smallest blocks (pyJedAI). Iterative blocking, which compares blocks again after adding merged matches, counts too (dynamic block cleaning). A written cap stays in its step (B4), and weighing pairs is 1.11.

- **1.11 Meta-blocking (pruning a weighted graph of the blocks):** comparison cleaning, a form of block processing that turns blocks into a graph with records as nodes and shared blocks as edges. Each edge gets a weight from the blocks its records share, and weak edges are dropped, over the whole graph or per record (pyJedAI, e.g. WEP, BLAST). A classifier trained on labelled pairs in place of weights is 3.2.

- **1.12 Progressive blocking (likely matches first, within a budget):** blocks or pairs are ordered so that likely matches reach the matcher first, and work stops at a budget (pay-as-you-go or budget-aware entity resolution). The order and the budget decide, in some methods also the matches found so far, as in progressive blocking with feedback (pBlocking). A fixed k per record is 1.7.

- **2.1 Self-supervised and weakly supervised blocking (model trained on unlabelled records):** a model, usually an encoder, is trained on the task's records by autoencoding or contrastive learning on augmented records, and nearest neighbours in its space are candidates (DeepBlocker, Sudowoodo). A classifier or learned scheme trained on pairs that only a rule or a similarity threshold labelled (self-training, weak supervision, e.g. FisherDisjunctive) is here too (B6). Used as is, an encoder is 2.3.

- **2.2 Clustering-based blocking (clusters fitted to the records):** a clustering fitted to the records decides which records can become candidates, e.g. k-means over record vectors. Canopy clustering by set thresholds is 1.9, and attribute clustering 1.4.

- **2.3 Embedding-based blocking (dense retrieval, vector-based blocking):** a pre-trained embedding model used as is (e.g. sentence-transformers, OpenAI embeddings) encodes each record's text as a vector, and its nearest neighbours (a top k, a minimum similarity or both) are candidates (PyDI's EmbeddingBlocker; FAISS, HNSW, pyJedAI). An approximate index, also LSH, only speeds this up. An encoder trained on the task's records is 2.1, one trained on labelled pairs 3.2 or 3.3.

- **2.4 Ensemble with at least one model (different families, one shared cut):** blockers, at least one a model (embeddings, an LLM, a decision model, a model fitted without labels), none supervised, each score or decide a pair, and a fixed rule (average, maximum, preset weights, majority vote) combines them, e.g. TF-IDF and embedding cosines. Two TF-IDF cosines stay 1.7, and a union of passes is no ensemble (R1, B5).

- **2.5 LLM-based blocking, zero-shot:** the pipeline prompts a generative LLM (e.g. GPT, Qwen), which writes a blocking key per record (equal keys form blocks), judges or ranks a retriever's candidates for a later matcher (e.g. ComEM's preliminary screening), or writes a key rule or test that the code then runs. An LLM that only picks the columns or the blocker is selection (B7).

- **2.6 Decision-model-based blocking (LLM-based model that returns a probability per answer option), zero-shot:** a decision model (e.g. TypeSafe's Jev, Perplexity Decider) answers a yes/no question per retrieved candidate pair and the pipeline keeps the pairs above a low threshold, or it scores a record's candidates and the pipeline keeps the top few. A choice question per record can also pick a category that serves as its block key.

- **3.1 Learned blocking rules (blocking-predicate learning, blocking schemes):** from labelled pairs the method learns an OR of ANDs of simple tests (predicates, each an attribute with a key function) that covers the known matches with few candidate pairs (dedupe, Zingg). Rules read off a trained tree count too, and a classifier that scores pairs is 3.2. A learned rule written into the code afterwards is a technique numbered 1.x (R2).

- **3.2 Machine-learning-based blocking (model trained on labelled record pairs):** a classifier such as logistic regression or a random forest learns from labelled pairs which pairs stay candidates, e.g. supervised meta-blocking, which scores the edges of 1.11 with block-based features. A neural encoder trained from scratch on labelled pairs is here too (e.g. AutoBlock; with positives from a shared identifier it is 2.1, B6). A fine-tuned pre-trained language model is 3.3.

- **3.3 PLM-based blocking (fine-tuned pre-trained language model such as BERT):** a pre-trained language model such as BERT, RoBERTa or T5, fine-tuned on labelled record pairs so that matches lie close together, encodes each record, and its nearest neighbours are candidates (supervised deep blocking; SC-Block, fine-tuned Sentence-BERT). A published checkpoint used as is stays here (R5). The same kind of encoder trained without labelled pairs is 2.1.

- **3.4 Ensemble with at least one supervised blocker (different families, one shared cut):** several blockers each score or decide a pair, and a fixed rule or a meta-learner trained on their scores combines them. A single classifier over the scores of blockers without labelled data is 3.2. Blockers of one family stay in that family, and a union of passes is no ensemble (B5).

- **3.5 LLM-based blocking with labelled pairs:** a generative LLM decides as in 2.5, but labelled record pairs reach it through its prompt (3.5.1) or through fine-tuning (3.5.2).

  - **3.5.1 LLM prompted with labelled pairs (few- or many-shot):** the prompt holds labelled record pairs as examples (a fixed set, or retrieved for each record) or rules derived from them.

  - **3.5.2 LLM fine-tuned on labelled pairs (also a published one used as is):** a generative LLM such as GPT or Llama, fine-tuned on labelled record pairs of this or similar tasks, writes keys or judges candidates.

- **3.6 Decision-model-based blocking with labelled pairs:** a decision model is used as in 2.6, but labelled record pairs reach it through its request (3.6.1) or through fine-tuning (3.6.2).

  - **3.6.1 Decision model prompted with labelled pairs (few- or many-shot):** the request holds labelled record pairs as examples (a fixed set, or retrieved for each record) or rules derived from them (e.g. by an LLM).

  - **3.6.2 Decision model fine-tuned on labelled pairs (also a published one used as is):** a decision model, fine-tuned on labelled record pairs of this or similar tasks, answers the questions of 2.6.

## Entity matching (19 techniques)

- **1.1 Identifier-based entity matching (equal identifier or key):** two records match when a shared identifier, a link value or a fixed key built from their attributes is equal, and nothing else is tested, so one miscoded value breaks the link. The literature calls this deterministic linkage or exact matching (e.g. a pandas merge on the key). Several keys tried in turn stay here, and any other test makes it 1.2.

- **1.2 Boolean match rules (conditions, vetoes and branches):** conditions on attributes, joined by AND, OR and NOT, give yes or no for a pair, often as an ordered list of accept branches and vetoes in which the first hit decides (a decision list). A condition may test a similarity (e.g. Magellan's BooleanRuleMatcher, linkage rules in Silk, matching dependencies). Where one total and its threshold decide, the family is 1.3.

- **1.3 Weighted scoring rules (weights or points summed, then a threshold):** comparators score several attributes, written weights or points sum to one total, and a written threshold decides (the linear combination of PyDI's RuleBasedMatcher; written Fellegi-Sunter weights). Vetoes (B2), second accept routes, thresholds per class of pair and fixed combinations of whole non-learning matchers (R1) stay here. Weights fitted on labelled pairs are 3.2, unless written into the rule (R2).

- **1.4 Match overrides (pairs or groups keyed by record ids):** a table sets the decision of the pairs or groups it names, e.g. must-match and must-not-match pairs, or lines that list the records of one entity, and the pipeline applies it as written, whoever judged them. The literature calls this clerical or manual review. The same judgments used to train a matcher are also a labelled set (R7, E4), and the matcher they train is not this family.

- **1.5 Threshold on one similarity (distance-based matching):** one string, token or TF-IDF similarity compares two records, on one attribute, on their joined text or with equal weights on a list of columns (the same comparison per column type), and pairs above a threshold match (e.g. PyDI's RuleBasedMatcher with one StringComparator; rapidfuzz, textdistance). The literature says distance-based or threshold-based matching. Comparisons chosen per attribute are 1.2 or 1.3 (E2).

- **1.6 Collective entity matching (decisions on related records depend on each other):** evidence passes between related records in rounds, e.g. from papers to authors (relational or graph-based entity resolution; SiGMa), or merged records are compared again (merging-based matching, Swoosh). A rule that reads only the pair is 1.2 or 1.3, record and relation equivalences estimated together (PARIS) 2.2, a model trained in the loop 2.1 (on labelled pairs a technique numbered 3.x).

- **2.1 Self-supervised and weakly supervised entity matching (model trained on pairs nobody judged):** a model is trained on pairs labelled only by a rule, a shared identifier or its own predictions (weak supervision, self-training; e.g. Febrl's two-step classification, Snorkel's labelling functions), or on synthetic positives, e.g. by contrastive learning on augmented records (E4).

- **2.2 Probabilistic record linkage (Fellegi-Sunter, estimated without labels):** each attribute has two probabilities, m that it agrees on a match and u on a non-match, estimated on unlabelled pairs, usually by expectation maximization. Their log ratios sum to a match weight that thresholds cut (Splink, recordlinkage's ECMClassifier, fastLink); Bayesian record linkage infers links directly (blink), PARIS together with relation equivalences. Written m and u are 1.3; written start values that expectation maximization then changes stay here; m and u from labelled pairs are 3.2, also when they only start the estimate.

- **2.3 Embedding-based entity matching:** a pre-trained embedding model encodes each record as a vector, and pairs whose vectors are similar enough (e.g. cosine) match, usually above a threshold. This catches synonyms that string similarity misses (PyDI's PLMBasedMatcher with model_type='embedding'; sentence-transformers, OpenAI embeddings; also a general cross-encoder used as is, R5). A cosine as one test in a written rule stays there (E2); as a classifier's feature it is 3.2.

- **2.4 Ensemble with at least one model:** a fixed rule (average, maximum, preset weights, majority vote) combines the scores or decisions of several matchers, at least one a model (embeddings, an LLM, a decision model, a model fitted without labels) and none supervised. Parts comparing single attributes make a rule (E2); without a model it is 1.3 (R1). Matchers of one family stay in that family, so three LLMs' majority is 2.5.

- **2.5 LLM-based entity matching, zero-shot:** the pipeline prompts a generative LLM (e.g. GPT, Qwen) with records and no labelled pairs. It judges a pair (PyDI's LLMBasedMatcher, MatchGPT), compares or selects candidates (ComEM), or groups records (in-context clustering). A chain of such prompts is one step, a prompt that only ranks candidates is blocking 2.5 (B2), and a rule that an LLM call in the code writes counts too (R3, E5).

- **2.6 Decision-model-based entity matching (LLM-based model that returns a probability per answer option), zero-shot:** a decision model (e.g. TypeSafe's Jev, Perplexity Decider) answers a yes/no question per record pair, or a choice question per record whose options are its candidates plus 'none', and the pipeline keeps pairs whose probability passes a threshold, or the most probable option. Pairs it defers to another model are a step of their own (R1).

- **2.7 Unsupervised pair classification (comparison vectors split into two groups):** a learner separates matches from non-matches without any labels, by splitting the comparison vectors of the candidate pairs into two groups (k-means, a mixture model; ZeroER, recordlinkage's KMeansClassifier). A written total that k-means splits in two counts here too; with a written threshold it is 1.3. Per-attribute m and u are 2.2.

- **3.1 Rule learning (matching rules learned from labelled pairs):** a search over rules uses labelled pairs to find a rule people can read, e.g. an operator tree by genetic programming or a Boolean formula by program synthesis, and the learned rule decides (e.g. GenLink in Silk). A fitted classifier is 3.2, also a decision tree, and a learned rule written into the code afterwards is a technique numbered 1.x (R2).

- **3.2 Machine-learning-based entity matching (classifier trained on labelled record pairs):** labelled pairs train a classifier such as logistic regression, a random forest or gradient boosting on attribute similarities or embedding distances, and the classifier decides each pair. This is the machine learning-based form of PyDI's rule-based matching (MLBasedMatcher; Magellan, dedupe). Fellegi-Sunter with m and u from labelled pairs, also when they only start the estimate (2.2), and deep learning without a PLM (e.g. DeepMatcher, DeepER) count here.

- **3.3 PLM-based entity matching (fine-tuned pre-trained language model such as BERT):** a pre-trained language model such as BERT, RoBERTa or T5 is fine-tuned on labelled pairs (PyDI's PLMBasedMatcher), also after pre-training on the task's records (Sudowoodo). It scores both records as one text (cross-encoder, e.g. Ditto, JointBERT, AnyMatch's GPT-2 classifier) or embeds each record so that matches lie close (bi-encoder, R-SupCon). A published checkpoint used as is stays here (R5).

- **3.4 Ensemble with at least one supervised matcher:** several matchers are combined into one decision by a fixed rule or by a meta-learner trained on their scores. A single classifier over the scores of matchers without labelled data only is 3.2, matchers of one family stay in that family, and picking one winner among matchers is selection (E5).

- **3.5 LLM-based entity matching with labelled pairs:** a generative LLM decides as in 2.5, but labelled pairs reach it through its prompt (3.5.1) or through fine-tuning (3.5.2).

  - **3.5.1 LLM prompted with labelled pairs (few- or many-shot):** the prompt holds labelled pairs as examples (a fixed set, or retrieved for each pair) or rules derived from them, e.g. PyDI's LLMBasedMatcher with such pairs as few_shots.

  - **3.5.2 LLM fine-tuned on labelled pairs (also a published one used as is):** a generative LLM such as GPT or Llama, fine-tuned on labelled pairs of this or similar tasks, decides each pair (e.g. Jellyfish).

- **3.6 Decision-model-based entity matching with labelled pairs:** a decision model is used as in 2.6, but labelled pairs reach it through its request (3.6.1) or through fine-tuning (3.6.2).

  - **3.6.1 Decision model prompted with labelled pairs (few- or many-shot):** the request holds labelled pairs as examples (a fixed set, or retrieved for each pair) or rules derived from them (e.g. by an LLM).

  - **3.6.2 Decision model fine-tuned on labelled pairs (also a published one used as is):** a decision model, fine-tuned on labelled pairs of this or similar tasks (e.g. Kev in KevDB), answers the questions of 2.6. A small output layer trained on such pairs on top of a frozen LLM counts here too, while a classifier on record embeddings is 3.2.

## Post-clustering (9 techniques)

- **4.1 Greedy one-to-one matching:** pairs of two sources are sorted by score and taken from the top, and a pair stays if neither record is used yet. It is fast but does not guarantee the best total (PyDI's GreedyOneToOneMatchingAlgorithm; pyJedAI's UniqueMappingClustering). A merge under a one-record-per-source test is 4.5; on two sources it gives the same pairs, so code that marks used records is 4.1, code that keeps clusters 4.5.

- **4.2 Maximum bipartite matching (one-to-one assignment):** the one-to-one pairing is computed for all pairs at once, with the largest total score (maximum weighted bipartite matching, the assignment problem, Hungarian algorithm; scipy's linear_sum_assignment) or, ignoring the scores, with the most pairs (PyDI's MaximumBipartiteMatching, E6). Assigning all of a source's records to existing clusters at once, by total score, counts here too, unlike an attach rule (E1).

- **4.3 Stable matching and best-match filtering:** a pair is judged only against the alternatives of its own two records, not by a global order (4.1) or total (4.2). In stable marriage no two records prefer each other to their partners. Simpler forms keep the best partner of one or both records (mutual best; PyDI's StableMatching) or drop accepted pairs that tie or lack a margin over the second best.

- **4.4 Connected component clustering (transitive closure):** records linked directly or through others form one entity, so if A matches B and B matches C, all three are one, and one wrong pair joins two entities. A cut on the pair score before the closure stays here (PyDI's ConnectedComponentClusterer and its fusion engine's grouping; networkx's connected_components, union-find). A test on two clusters before each merge makes it 4.5.

- **4.5 Constrained clustering (source-consistent clustering, test before each merge):** accepted pairs are taken in turn, usually by score, and two clusters merge only if a test on them holds. The usual test allows one record per duplicate-free source (multi-source clustering; FAMER's CLIP, MSCD-HAC); further tests refuse a merge on an attribute conflict or a known non-match (cannot-link constraints). Without a test it is 4.4, with one only after closure 4.9.

- **4.6 Center clustering (records join a chosen center record):** some records become centers and others join one center, so clusters are star-shaped and chains do not grow as in 4.4. Center takes the pairs in score order, merge-center also joins clusters whose centers are similar to the same record, star picks the records with the most neighbours, and Ricochet picks seeds and reassigns records to them (pyJedAI's CenterClustering, MergeCenterClustering, RicochetSRClustering).

- **4.7 Correlation clustering (clusters that fit all pairs best, also Markov and cut clustering):** clusters are chosen to disagree least with all positive and negative pairs (records as nodes, pairs as edges), often by a random pivot (a record that collects its neighbours) or random moves (pyJedAI's CorrelationClustering). Markov clustering (random walks) and cut clustering (minimum cuts) count here. A cut that only repairs one cluster is 4.9.

- **4.8 Hierarchical clustering (agglomerative):** each record starts alone, and the two closest clusters merge until a stop rule holds (a target number of clusters, a similarity threshold). The linkage (single, complete, average or centroid) sets what closest means (PyDI's HierarchicalClusterer; dedupe, scipy). With a test before each merge, e.g. one record per source, it is 4.5. Single linkage cut at a similarity threshold gives the same clusters as the closure of the pairs above that threshold: the step is 4.8 where a hierarchical clusterer computes it and 4.4 where the code takes the closure (E6).

- **4.9 Cluster repair (splitting existing clusters):** clusters are split or corrected until a test on the cluster holds, e.g. by dropping the weakest pair, by a minimum cut between two records of one source, or by detaching a member that contradicts the others (SplitMerge). Re-clustering the members of an existing cluster (e.g. average linkage with a threshold) counts here too, not in 4.8, as a cut that only repairs one cluster does (4.7), while further rounds of a merge or an assignment that move records between clusters stay in its step (E1). A test before each merge is 4.5, and a classifier or an LLM that decides the repair keeps its own technique of entity matching, numbered 2.x or 3.x.

## Data fusion (27 techniques)

- **1.1 Arbitrary value (first available or random value; take the information, roll the dice):** the first non-empty value in arbitrary order wins, e.g. by row order or record id, or a random one, so nothing about the values or sources decides (PyDI's first_non_null and random_value). It fills gaps (slot filling) but looks at no contradiction. A written order, also a sort by it or SQL's COALESCE, is 1.2.

- **1.2 Source preference (trust your friends, source priority, Choose, FavorSources):** a written order of sources or trust table decides, and the preferred source's value wins, whether or not a conflict exists (metadata-based conflict avoidance). The order can differ per attribute, and a list of allowed sources counts too (PyDI's prefer_higher_trust with written numbers; favour_sources, see D4). Trust computed from the data is 1.15, from labelled values 3.1 (D2).

- **1.3 Voting (majority vote):** the most frequent value wins (instance-based, deciding conflict resolution). Values count as the same when they or their keys are equal, and a key comes from one value alone (lowercase letters, sorted tokens, the year of a date). Each record or source has one vote, or a source a written weight (PyDI's voting, weighted_voting, D4). A yes/no test on two values is 1.4, a similarity or a numeric tolerance 1.13.

- **1.4 Grouped vote (vote over values a written test joins):** a vote as in 1.3, but values count as the same when a written yes/no test on the two holds, e.g. one contains the other ('Bayern' joins 'FC Bayern München') or several written conditions hold together. The largest group gives its most frequent, median or longest value. One similarity or distance with a cut, also a numeric tolerance, is 1.13.

- **1.5 Value-property selection (longest, largest or latest value, deciding functions):** one property of the candidate decides, however many sources hold it, e.g. the longest string, the smallest number, the latest date or the most specific or general value (a day over a year, a taxonomy's deeper term or common ancestor) (PyDI's longest_string, shortest_string, most_complete, maximum, minimum, earliest, most_recent). A test for damage is 1.6, a timestamp beside the value 1.7.

- **1.6 Quality-based selection (highest quality score, MaxIQ):** a quality score rates each candidate, a stored rating or a written score (signs of damage, words found in the cluster's other fields), and the best wins. The score can include a similarity or frequency (D1). A test that lets a candidate vote only if those fields support it counts too (the vote is its own step). A rating per source is 1.2.

- **1.7 Recency-based selection (keep up to date, most recent by a timestamp):** a metadata field beside the value decides, usually a timestamp, and the value of the latest record wins (metadata-based, deciding conflict resolution). Other usage data stored per record, such as edit counts (most active), counts too. PyDI's most_recent compares the date values themselves and is 1.5 (D4).

- **1.8 Numeric aggregation (meet in the middle, mediating functions):** a statistic of the cell's numbers is the fused value, which may be a number no source holds, e.g. the average, the median, the sum or a robust estimator such as a trimmed mean (PyDI's average, median, sum_values). The value nearest such a statistic counts too, e.g. as a tie-break. The largest or smallest number is a pick and so 1.5.

- **1.9 Set combination (union, intersection, set-valued attributes):** the members' lists become one list by a set operation, or an item stays if at least k sources hold it (PyDI's union, intersection, intersection_k_sources). Removing repeated items by a key, ordering by how many members hold an item and a written cap stay in the step. If one member's whole list wins, what picks it decides the family (1.2, 1.3, 1.13).

- **1.10 Corresponding-value selection (choose corresponding, choose depending, attributes kept together):** what fusion chose for one attribute decides another. It takes the value of the record that gave the first (the currency of the record whose price won), or a written test between the two removes a candidate (a last page below the fused first page). A record picked for several attributes by how full it is counts too, its gaps filled from the next fullest.

- **1.11 Conflict left open (pass it on, consider all possibilities, no gossiping):** all conflicting values stay, as a set or concatenated, for a later user (conflict ignorance), or the cell stays empty as soon as sources disagree, so that only sure facts are reported (conflict avoidance, consistent answers). Combining the items of a list attribute is 1.9, also where a union wrongly splits a single value at a separator (D4).

- **1.12 Per-entity value overrides (keyed by entity id):** the fused value of single entities is set by their id rather than by a rule, e.g. a table of values picked after reading the clusters, whoever picked them (clerical review, data stewardship). A table keyed by source is 1.2.

- **1.13 Similarity vote (clustered vote, similarity-weighted vote, medoid value):** one similarity or distance measure decides which candidates support each other, by a cut or a sum, and the best-supported candidate wins, e.g. prices within 1% (199.99 and 200.00 outvote 249) or the medoid, the value most similar to all others (WInte.r's ClusteredVote; rapidfuzz, Jaccard). Inside a written test with several conditions it stays there (D1), and for several attributes at once it is 1.14.

- **1.14 Canonical record selection by similarity (medoid record, canonicalization, representative record):** the record most similar to the others of its cluster (the medoid, by e.g. token Jaccard or TF-IDF cosine, also on one attribute) gives several attributes at once. The result is often called the golden or survivor record. A similarity choice for one attribute is 1.13, a record picked by a fixed rule 1.1, 1.2 or 1.10.

- **1.15 Corpus-statistics-based selection (most complete source, trust from fill rate or agreement, value frequencies):** a number counted over more than the cluster, usually all records (the corpus), decides, directly or as trust or a vote weight, e.g. a source's share of non-empty values. A model trained on values only a rule produced is 2.1 (D7). Written numbers are 1.2 to 1.4 (D2), trust and values that feed each other 2.4.

- **2.1 Self-supervised and weakly supervised data fusion (model trained on values nobody judged):** a model is trained on values that only a rule marked as right, e.g. cells where all sources agree, values passing labelling functions (weak supervision) or its own earlier picks (self-training), and scores the candidates of the other cells (e.g. HoloClean, trained on the cells it takes to be clean; R4, D7). Trust counted on such values is 1.15.

- **2.2 Copy detection (sources that copy each other are discounted, source dependence, AccuCopy, Depen):** the method estimates from all claims which sources copy from each other, chiefly from shared false values, and discounts the votes of likely copiers, so that a copied value does not count as independent evidence. Reliability per source alone is 2.4.

- **2.3 Embedding-based data fusion (pre-trained embeddings):** a pre-trained embedding model encodes candidates or records as vectors, and their similarity (e.g. cosine) takes the place of the similarity in 1.13 or 1.14. This catches synonyms that string similarity misses (sentence-transformers, OpenAI embeddings). Truth discovery that learns its own vectors, such as CASE, is 2.4.

- **2.4 Truth discovery (source reliability and true values estimated together):** over all claims of an attribute (one source's value for one entity), the method estimates reliability and truth, each from the other, so a minority value can win. Forms are iterative (TruthFinder, ACCU, AccuSim), optimization-based (CRH), probabilistic graphical models (LTM, knowledge-based trust started from default values) and embedding-based (CASE). A fixed-weight ensemble stays here; one round without feedback is 1.15.

- **2.5 LLM-based data fusion, zero-shot:** the pipeline prompts a generative LLM (e.g. GPT, Qwen) with a conflicting cell's attribute and candidates, often with their sources, and the LLM picks a candidate, groups equivalent values for a vote, or writes a value, also one no candidate holds, from its own knowledge or a web search. A resolver written in such a call counts too; only naming a resolver is selection (D3).

- **2.6 Decision-model-based data fusion (LLM-based model that returns a probability per answer option), zero-shot:** a decision model (e.g. TypeSafe's Jev, Perplexity Decider) answers a choice question per conflicting cell, whose options are the candidates plus 'none' and possibly vocabulary terms, or a yes/no question per candidate. The code writes the most probable option, usually only if its probability passes a threshold, or for lists all values above a cut.

- **3.1 Source accuracy from labelled values (sampled trust):** the share of correct values of each source, overall or per attribute, is counted on labelled entities or on source cells judged right or wrong, and this number decides, as trust, a vote weight, one best source or a source order (D2, D3). A trained model is 3.2, counts that only start an iterative estimate 3.4. The same numbers written into the code afterwards are a technique numbered 1.x (D2).

- **3.2 Machine-learning-based data fusion (model trained on labelled values):** a model trained on entities with expected values or on source cells judged right or wrong scores each candidate from features of the value, its source and the cluster, and the best wins, e.g. classifiers (Record Fusion, knowledge fusion in Knowledge Vault), a trained selector per cell, or logistic regression over source features (SLiMFast with labels, D7). A model trained on pairs of values judged to be one value or not that groups the candidates for a vote, and costs for choosing a canonical form, learned on labelled values, count too.

- **3.3 PLM-based data fusion (fine-tuned pre-trained language model such as BERT):** a pre-trained language model such as BERT, RoBERTa or T5 is fine-tuned on labelled values, e.g. as a classifier that reads an attribute and one candidate in their context, and then scores the candidates of new cells. A published checkpoint used as is stays here (R5). A fine-tuned generative LLM is 3.5.2.

- **3.4 Semi-supervised truth discovery (truth discovery steered by labelled values):** labelled values start or steer the estimate of 2.4. They set the sources' first accuracies (gold-standard initialization, PopAccu+, knowledge-based trust started from a gold standard) or pass confidence from labelled to unlabelled facts (SSTF). An ensemble of truth discovery methods with weights from labelled values counts too.

- **3.5 LLM-based data fusion with labelled values:** a generative LLM decides as in 2.5, but labelled values reach it through its prompt (3.5.1) or through fine-tuning (3.5.2).

  - **3.5.1 LLM prompted with labelled values (few- or many-shot):** the prompt holds labelled cells (candidates with the expected value) as examples (a fixed set, or retrieved for each cell, as in in-context learning for conflict resolution, ICLCR) or rules derived from them, e.g. the accuracy of each source.

  - **3.5.2 LLM fine-tuned on labelled values (also a published one used as is):** a generative LLM such as GPT or Llama, fine-tuned on labelled cells of this or similar tasks, picks or writes each value.

- **3.6 Decision-model-based data fusion with labelled values:** a decision model is used as in 2.6, but labelled values reach it through its request (3.6.1) or through fine-tuning (3.6.2).

  - **3.6.1 Decision model prompted with labelled values (few- or many-shot):** the request holds labelled cells as examples (a fixed set, or retrieved for each cell) or rules derived from them (e.g. by an LLM).

  - **3.6.2 Decision model fine-tuned on labelled values (also a published one used as is):** a decision model, fine-tuned on labelled cells of this or similar tasks, answers the questions of 2.6.
