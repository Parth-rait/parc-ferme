# RAG retrieval errors (first measurement)

Date: 2026-12-01

Corpus and parser key (manifest, PDFs, pdfs.py, pypdf) sha256 `7cb48aeba49056af373ed75b6f547bc8cfcb56ed65272264b427d343195931e0`; 12213 passages, 3779 article versions. Golden questions: 45 (45 run). Retrieval only, no model: citation validity and invalid_citation, unsupported_claim and wrong_refusal are not measured. Event starts read for seasons 2022 to 2024 only.

| metric | bm25 | hybrid |
|---|---|---|
| ndcg_at_10 | 0.725 | 0.761 |
| recall_at_5 | 0.800 | 0.875 |
| missed_retrieval | 5 | 3 |
| wrong_issue_or_date | 0 | 0 |
| wrong_article | 11 | 14 |
| partial_answer | 0 | 0 |
| citation_validity and answer error modes | not measured | not measured |

## Relevant articles absent from the versions

None.

## Questions that are not a clean hit

Clean hit: rank 1 relevant, all relevant articles in the top 5, right issue. Rank is of the first relevant article in the top 10 (none = not in top 10). Top 3 as (doc, article, issue in force).

- q01 [bm25] rank=6 error=wrong_article relevant=[('FIA 2022 Formula 1 Sporting Regulations', '6.4', 9)] top3=[('FIA 2022 Formula 1 Sporting Regulations', '49.3', 9), ('FIA 2022 Formula 1 Sporting Regulations', '39.3', 9), ('FIA 2022 Formula 1 Sporting Regulations', '28.1', 9)]
- q01 [hybrid] rank=2 error=wrong_article relevant=[('FIA 2022 Formula 1 Sporting Regulations', '6.4', 9)] top3=[('FIA 2022 Formula 1 Sporting Regulations', '39.3', 9), ('FIA 2022 Formula 1 Sporting Regulations', '6.4', 9), ('FIA 2022 Formula 1 Sporting Regulations', '58.12', 9)]
- q03 [hybrid] rank=2 error=wrong_article relevant=[('FIA 2022 Formula 1 Sporting Regulations', '28.2', None)] top3=[('FIA 2022 Formula 1 Sporting Regulations', '29.2', 9), ('FIA 2022 Formula 1 Sporting Regulations', '28.2', 9), ('FIA 2022 Formula 1 Sporting Regulations', '28.3', 9)]
- q04 [bm25] rank=None error=missed_retrieval relevant=[('FIA 2022 Formula 1 Sporting Regulations', '22.1', None)] top3=[('FIA 2022 Formula 1 Sporting Regulations', '58.3', 9), ('FIA 2022 Formula 1 Sporting Regulations', '34.14', 9), ('FIA 2022 Formula 1 Sporting Regulations', '30.5', 9)]
- q04 [hybrid] rank=None error=missed_retrieval relevant=[('FIA 2022 Formula 1 Sporting Regulations', '22.1', None)] top3=[('FIA 2022 Formula 1 Sporting Regulations', '32.4', 9), ('FIA 2022 Formula 1 Sporting Regulations', '44.1', 9), ('FIA 2022 Formula 1 Sporting Regulations', '54.3', 9)]
- q05 [bm25] rank=5 error=wrong_article relevant=[('FIA 2022 Formula 1 Sporting Regulations', '24.1', None)] top3=[('FIA 2022 Formula 1 Sporting Regulations', '45.3', 9), ('FIA 2022 Formula 1 Sporting Regulations', '25.1', 9), ('FIA 2022 Formula 1 Sporting Regulations', '63.3', 9)]
- q05 [hybrid] rank=2 error=wrong_article relevant=[('FIA 2022 Formula 1 Sporting Regulations', '24.1', None)] top3=[('FIA 2022 Formula 1 Sporting Regulations', '25.1', 9), ('FIA 2022 Formula 1 Sporting Regulations', '24.1', 9), ('FIA 2022 Formula 1 Sporting Regulations', '25.2', 9)]
- q06 [bm25] rank=4 error=wrong_article relevant=[('FIA 2022 Formula 1 Sporting Regulations', '30.2', None)] top3=[('FIA 2022 Formula 1 Sporting Regulations', '30.3', 9), ('FIA 2022 Formula 1 Sporting Regulations', '1.1', 9), ('FIA 2022 Formula 1 Sporting Regulations', '3.6', 9)]
- q07 [bm25] rank=None error=missed_retrieval relevant=[('FIA 2022 Formula 1 Sporting Regulations', '32.5', 6)] top3=[('FIA 2022 Formula 1 Sporting Regulations', '45.3', 6), ('FIA 2022 Formula 1 Sporting Regulations', '1.1', 6), ('FIA 2022 Formula 1 Sporting Regulations', '44.1', 6)]
- q07 [hybrid] rank=8 error=wrong_article relevant=[('FIA 2022 Formula 1 Sporting Regulations', '32.5', 6)] top3=[('FIA 2022 Formula 1 Sporting Regulations', '19.3', 6), ('FIA 2022 Formula 1 Sporting Regulations', '42.2', 6), ('FIA 2022 Formula 1 Sporting Regulations', '1.1', 6)]
- q10 [bm25] REFUSAL expected (retrieval metrics do not apply). Retrieval returns: [('FIA 2022 Formula 1 Sporting Regulations', '36.3', 9), ('FIA 2022 Formula 1 Sporting Regulations', '28.1', 9), ('FIA 2022 Formula 1 Sporting Regulations', '25.4', 9)]
- q10 [hybrid] REFUSAL expected (retrieval metrics do not apply). Retrieval returns: [('FIA 2022 Formula 1 Sporting Regulations', '36.3', 9), ('FIA 2022 Formula 1 Sporting Regulations', '28.1', 9), ('FIA 2022 Formula 1 Sporting Regulations', '25.2', 9)]
- q11 [bm25] rank=9 error=wrong_article relevant=[("2023 Qatar Grand Prix - Race Director's Event Notes", '24', 4)] top3=[('FIA 2023 Formula 1 Sporting Regulations', '30.5', 6), ('FIA 2023 Formula 1 Sporting Regulations', '5.5', 6), ('FIA 2023 Formula 1 Sporting Regulations', '5.3', 6)]
- q11 [hybrid] rank=2 error=wrong_article relevant=[("2023 Qatar Grand Prix - Race Director's Event Notes", '24', 4)] top3=[('FIA 2023 Formula 1 Sporting Regulations', '30.5', 6), ("2023 Qatar Grand Prix - Race Director's Event Notes", '24', 4), ('FIA 2023 Formula 1 Sporting Regulations', '30.7', 6)]
- q16 [hybrid] rank=6 error=wrong_article relevant=[('FIA 2023 Formula 1 Sporting Regulations', '22.1', 8)] top3=[('FIA 2023 Formula 1 Sporting Regulations', '1.4', 8), ('FIA 2023 Formula 1 Sporting Regulations', '50.1', 8), ('FIA 2023 Formula 1 Sporting Regulations', '54.3', 8)]
- q17 [bm25] rank=2 error=wrong_article relevant=[('FIA 2023 Formula 1 Sporting Regulations', '24.1', 8)] top3=[('FIA 2023 Formula 1 Sporting Regulations', '25.1', 8), ('FIA 2023 Formula 1 Sporting Regulations', '24.1', 8), ('FIA 2023 Formula 1 Sporting Regulations', '25.2', 8)]
- q17 [hybrid] rank=3 error=wrong_article relevant=[('FIA 2023 Formula 1 Sporting Regulations', '24.1', 8)] top3=[('FIA 2023 Formula 1 Sporting Regulations', '25.1', 8), ('FIA 2023 Formula 1 Sporting Regulations', '25.2', 8), ('FIA 2023 Formula 1 Sporting Regulations', '24.1', 8)]
- q21 [bm25] REFUSAL expected (retrieval metrics do not apply). Retrieval returns: [('FIA 2023 Formula 1 Sporting Regulations', '9.2', 8), ('FIA 2023 Formula 1 Sporting Regulations', '63.3', 8), ('FIA 2023 Formula 1 Sporting Regulations', '1.4', 8)]
- q21 [hybrid] REFUSAL expected (retrieval metrics do not apply). Retrieval returns: [('FIA 2023 Formula 1 Sporting Regulations', '1.4', 8), ('FIA 2023 Formula 1 Sporting Regulations', '1.1', 8), ('FIA 2023 Formula 1 Sporting Regulations', '8.3', 8)]
- q24 [hybrid] rank=3 error=wrong_article relevant=[("2024 Italian Grand Prix - Race Director's Event Notes", '14', None)] top3=[('FIA 2024 Formula 1 Sporting Regulations', '1.1', 7), ("2024 Italian Grand Prix - Race Director's Event Notes", '8', 4), ("2024 Italian Grand Prix - Race Director's Event Notes", '14', 4)]
- q26 [hybrid] rank=3 error=wrong_article relevant=[("2024 Miami Grand Prix - Race Director's Event Notes", '14', 2)] top3=[("2024 Miami Grand Prix - Race Director's Event Notes", '7', 2), ('FIA 2024 Formula 1 Sporting Regulations', '1.1', 6), ("2024 Miami Grand Prix - Race Director's Event Notes", '14', 2)]
- q31 [bm25] rank=None error=missed_retrieval relevant=[('FIA 2024 Formula 1 Sporting Regulations', '22.1', 7)] top3=[('FIA 2024 Formula 1 Sporting Regulations', '51.2', 7), ('FIA 2024 Formula 1 Sporting Regulations', '44.1', 7), ('FIA 2024 Formula 1 Sporting Regulations', '50.1', 7)]
- q31 [hybrid] rank=None error=missed_retrieval relevant=[('FIA 2024 Formula 1 Sporting Regulations', '22.1', 7)] top3=[('FIA 2024 Formula 1 Sporting Regulations', '32.4', 7), ('FIA 2024 Formula 1 Sporting Regulations', '5.4', 7), ('FIA 2024 Formula 1 Sporting Regulations', '58.13', 7)]
- q32 [hybrid] rank=3 error=wrong_article relevant=[('FIA 2024 Formula 1 Sporting Regulations', '7.2', None)] top3=[('FIA 2024 Formula 1 Sporting Regulations', '6.4', 7), ('FIA 2024 Formula 1 Sporting Regulations', '6.1', 7), ('FIA 2024 Formula 1 Sporting Regulations', '7.2', 7)]
- q33 [bm25] rank=None error=missed_retrieval relevant=[('FIA 2024 Formula 1 Sporting Regulations', '5.4', None)] top3=[('FIA 2024 Formula 1 Sporting Regulations', '1.1', 7), ('FIA 2024 Formula 1 Sporting Regulations', '37.2', 7), ('FIA 2024 Formula 1 Sporting Regulations', '38.3', 7)]
- q33 [hybrid] rank=3 error=wrong_article relevant=[('FIA 2024 Formula 1 Sporting Regulations', '5.4', None)] top3=[('FIA 2024 Formula 1 Sporting Regulations', '19.1', 7), ('FIA 2024 Formula 1 Sporting Regulations', '37.6', 7), ('FIA 2024 Formula 1 Sporting Regulations', '5.4', 7)]
- q34 [bm25] REFUSAL expected (retrieval metrics do not apply). Retrieval returns: [('FIA 2024 Formula 1 Sporting Regulations', '35.3', 7), ('FIA 2024 Formula 1 Sporting Regulations', '9.2', 7), ('FIA 2024 Formula 1 Sporting Regulations', '30.6', 7)]
- q34 [hybrid] REFUSAL expected (retrieval metrics do not apply). Retrieval returns: [('FIA 2024 Formula 1 Sporting Regulations', '35.3', 7), ('FIA 2024 Formula 1 Sporting Regulations', '35.1', 7), ('FIA 2024 Formula 1 Sporting Regulations', '35.2', 7)]
- q35 [bm25] REFUSAL expected (retrieval metrics do not apply). Retrieval returns: [('FIA 2024 Formula 1 Sporting Regulations', '45.3', 7), ('FIA 2024 Formula 1 Sporting Regulations', '6.9', 7), ('FIA 2024 Formula 1 Sporting Regulations', '6.2', 7)]
- q35 [hybrid] REFUSAL expected (retrieval metrics do not apply). Retrieval returns: [('FIA 2024 Formula 1 Sporting Regulations', '6.2', 7), ('FIA 2024 Formula 1 Sporting Regulations', '6.9', 7), ('FIA 2024 Formula 1 Sporting Regulations', '8.3', 7)]
- q36 [bm25] rank=None error=missed_retrieval relevant=[('FIA 2025 Formula 1 Sporting Regulations', '6.4', 5)] top3=[('FIA 2025 Formula 1 Sporting Regulations', '28.1', 5), ('FIA 2025 Formula 1 Sporting Regulations', '39.4', 5), ('FIA 2025 Formula 1 Sporting Regulations', '9.2', 5)]
- q36 [hybrid] rank=None error=missed_retrieval relevant=[('FIA 2025 Formula 1 Sporting Regulations', '6.4', 5)] top3=[('FIA 2025 Formula 1 Sporting Regulations', '28.1', 5), ('FIA 2025 Formula 1 Sporting Regulations', '5.4', 5), ('FIA 2025 Formula 1 Sporting Regulations', '55.15', 5)]
- q37 [bm25] rank=10 error=wrong_article relevant=[('FIA 2025 Formula 1 Sporting Regulations', '32.4', 5)] top3=[('FIA 2025 Formula 1 Sporting Regulations', '26.12', 5), ('FIA 2025 Formula 1 Sporting Regulations', '38.2', 5), ('FIA 2025 Formula 1 Sporting Regulations', '15.6', 5)]
- q37 [hybrid] rank=3 error=wrong_article relevant=[('FIA 2025 Formula 1 Sporting Regulations', '32.4', 5)] top3=[('FIA 2025 Formula 1 Sporting Regulations', '23.1', 5), ('FIA 2025 Formula 1 Sporting Regulations', '38.2', 5), ('FIA 2025 Formula 1 Sporting Regulations', '32.4', 5)]
- q38 [bm25] rank=2 error=wrong_article relevant=[('FIA 2025 Formula 1 Sporting Regulations', '30.5', 5)] top3=[('FIA 2025 Formula 1 Sporting Regulations', '30.2', 5), ('FIA 2025 Formula 1 Sporting Regulations', '30.5', 5), ('FIA 2025 Formula 1 Sporting Regulations', '9.2', 5)]
- q38 [hybrid] rank=2 error=wrong_article relevant=[('FIA 2025 Formula 1 Sporting Regulations', '30.5', 5)] top3=[('FIA 2025 Formula 1 Sporting Regulations', '30.2', 5), ('FIA 2025 Formula 1 Sporting Regulations', '30.5', 5), ('FIA 2025 Formula 1 Sporting Regulations', '32.4', 5)]
- q41 [bm25] rank=4 error=wrong_article relevant=[('FIA 2025 Formula 1 Sporting Regulations', '5.4', None)] top3=[('FIA 2025 Formula 1 Sporting Regulations', '1.1', 5), ('FIA 2025 Formula 1 Sporting Regulations', '45.5', 5), ('FIA 2025 Formula 1 Sporting Regulations', '28.1', 5)]
- q42 [bm25] rank=2 error=wrong_article relevant=[('FIA 2023 Formula 1 Sporting Regulations', '28.2', 4)] top3=[('FIA 2023 Formula 1 Sporting Regulations', '5.4', 4), ('FIA 2023 Formula 1 Sporting Regulations', '28.2', 4), ('FIA 2023 Formula 1 Sporting Regulations', '8.3', 4)]
- q43 [bm25] REFUSAL expected (retrieval metrics do not apply). Retrieval returns: [('FIA 2023 Formula 1 Sporting Regulations', '1.1', 6), ("2023 Qatar Grand Prix - Race Director's Event Notes", '11', 4), ('FIA 2023 Formula 1 Sporting Regulations', '5.4', 6)]
- q43 [hybrid] REFUSAL expected (retrieval metrics do not apply). Retrieval returns: [('FIA 2023 Formula 1 Sporting Regulations', '1.4', 6), ('FIA 2023 Formula 1 Sporting Regulations', '1.1', 6), ("2023 Qatar Grand Prix - Race Director's Event Notes", '11', 4)]
- q44 [bm25] rank=4 error=wrong_article relevant=[('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B8.2.2', None)] top3=[('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B8.2.3', 8), ('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B5.9.6', 8), ('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B3.3.2', 8)]
- q44 [hybrid] rank=2 error=wrong_article relevant=[('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B8.2.2', None)] top3=[('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B8.2.3', 8), ('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B8.2.2', 8), ('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B1.7.3', 8)]
- q45 [bm25] rank=3 error=wrong_article relevant=[('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B1.6.3', 8)] top3=[('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B5.6.2', 8), ('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B5.10.3', 8), ('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B1.6.3', 8)]

## Specific checks

- q22 (At the 2024 Italian Grand Prix, what must a driver do if he misses Turn 4 and goes straight on?): hybrid top 5 [("2024 Italian Grand Prix - Race Director's Event Notes", '16.2', 4), ("2024 Italian Grand Prix - Race Director's Event Notes", '16.1', 4), ("2024 Italian Grand Prix - Race Director's Event Notes", '8', 4), ("2024 Italian Grand Prix - Race Director's Event Notes", '25', 4), ('FIA 2024 Formula 1 Sporting Regulations', '54.4', 7)]
  - relevant text of 2024 Italian Grand Prix - Race Director's Event Notes 16.2: '16.2 Escape Road at Turn 4 – Turn 5\nAny driver going straight and who misses Turn 4 and passes to the right of the gravel\ntrap must stay to the right of the yellow line and the yellow bollard, he may re-join the track at the far\nend of the asphalt run-off area after the exit of Turn 5.'
- q36 (Does setting the fastest lap earn a championship point in 2025?): hybrid top 5 [('FIA 2025 Formula 1 Sporting Regulations', '28.1', 5), ('FIA 2025 Formula 1 Sporting Regulations', '5.4', 5), ('FIA 2025 Formula 1 Sporting Regulations', '55.15', 5), ('FIA 2025 Formula 1 Sporting Regulations', '39.4', 5), ('FIA 2025 Formula 1 Sporting Regulations', '7.2', 5)]
- q44 (How many engines (ICE) may each driver use over the 2026 season?): hybrid top 5 [('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B8.2.3', 8), ('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B8.2.2', 8), ('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B1.7.3', 8), ('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B1.7.1', 8), ('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B6.3.4', 8)]
  - relevant text of FIA 2026 Formula 1 Regulations - Section B [Sporting] B8.2.2: 'B8.2.2 In each Championship, unless a driver drives for more than one (1) Competitor (Article B8.2.7), and\nsubject to the additions described below, each driver may use no more than:\na. 3 engines (ICE): an engine, for the purposes of this Article, will be considered to be all the\ncomponents respectively listed as “ICE” and “INC” in the “PU Element” and “Sealed\nPerimeter” Columns in Appendix C4, with the exception of the components considered as PU-\nANC below.\nb. 3 turbochargers (TC): a turbocharger, for the purposes of this Article, will be considered to be\nall the components respectively listed as “TC” and “INC” in the “PU Element” and “Sealed\nPerimeter” Columns in Appendix C4.\nc. 3 exhaust'
- q45 (What is the pit lane speed limit under the 2026 sporting regulations?): hybrid top 5 [('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B1.6.3', 8), ('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B5.6.2', 8), ('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B5.10.3', 8), ('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B5.2.2', 8), ('FIA 2026 Formula 1 Regulations - Section B [Sporting]', 'B5.13.3', 8)]
  - relevant text of FIA 2026 Formula 1 Regulations - Section B [Sporting] B1.6.3: 'B1.6.3 Driving in the Pit Entry Road, Pit Lane And Pit Exit Road\na. A speed limit of 80km/h will be imposed in the Pit Lane during the whole Competition.\nHowever, to ensure the safe and orderly conduct of the Competition this limit may be amended\nby the Race Director.\ni. Any Competitor whose driver exceeds the limit during any free practice session, qualifying\nsession, or sprint qualifying session will be fined €100 for each km/h above the limit, up to\na maximum of €1000.\nii. In accordance with Article B1. 9.3 the stewards may impose an additional penalty if they\nsuspect a driver was speeding in order to gain any sort of advantage.\niii. During a TTCS, the stewards may impose either a 5-Secon'

## Changes made to the parser after seeing golden results

1. Strike-through removal. 2025 art 6.4 and Monza V4 16.2 checks (q22 and q36) were
   Neeti's pre-announced checks.
2. The 2026 splitter fix, made after the first run showed q44 and q45 missing because
   contents lines were read as articles.

| run | mode | ndcg@10 | recall@5 | missed_retrieval | wrong_article |
|---|---|---|---|---|---|
| first | bm25 | 0.702 | 0.750 | 7 | 9 |
| first | hybrid | 0.721 | 0.825 | 5 | 13 |
| second | bm25 | 0.725 | 0.800 | 5 | 11 |
| second | hybrid | 0.761 | 0.875 | 3 | 14 |
| third | bm25 | 0.725 | 0.800 | 5 | 11 |
| third | hybrid | 0.761 | 0.875 | 3 | 14 |

These were parser bugs found by golden failures, not retrieval tuning; no ranking parameter,
weight, model or threshold was changed.

Later fixes (third run, after the second independent review; metrics unchanged on these 45 questions):

- Per-glyph strike removal (struck words inside a longer text run), ligature normalisation
  (NFKC), contents-page and appendix handling for 2026 (appendices B1 to B4 kept, only the
  approved-changes appendix cut), PDF hash check. Corpus: 11763 to 12213 passages, 4218 to
  3779 article versions.


Proposed targets are not tuned toward; these are the first measurements.
