# Evaluation results

Files: `route.jsonl`, `h2_rerun.jsonl`, `h2_nograph.jsonl`, `h2_nofacts.jsonl`

## Overall

| System | Answers | Accuracy | Key-fact recall | Unanswerable correct | False refusals | File hit | Median s | Mean s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| hybrid2 | 26 | 96% | 98% | 100% | 0% | 100% | 130 | 116 |
| hybrid2+h2_nofacts | 26 | 85% | 92% | 100% | 0% | 100% | 119 | 114 |
| hybrid2+h2_nograph | 26 | 62% | 80% | 100% | 0% | – | 29 | 32 |
| hybrid2+rerun | 26 | 96% | 98% | 100% | 0% | 100% | 139 | 123 |

## Checked by hand

Each answer read and marked right (1), partly right (0.5) or wrong (0). Agreement = how often the automatic score gives the same right/wrong verdict.

| System | Checked | Fully right | Score with half credit | Automatic accuracy | Agreement |
| --- | ---: | ---: | ---: | ---: | ---: |
| hybrid2 | 26 | 92% | 96% | 96% | 96% |
| hybrid2+h2_nofacts | 26 | 81% | 88% | 85% | 88% |
| hybrid2+h2_nograph | 26 | 65% | 73% | 62% | 88% |
| hybrid2+rerun | 26 | 92% | 96% | 96% | 96% |

Fully right by question type (by hand):

| System | fact | multihop | global | station | unanswerable | multilingual | suitability | route |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| hybrid2 | 100% (1) | 75% (8) | – | 100% (5) | 100% (2) | 100% (2) | 100% (8) | – |
| hybrid2+h2_nofacts | 100% (1) | 75% (8) | – | 80% (5) | 100% (2) | 100% (2) | 75% (8) | – |
| hybrid2+h2_nograph | 0% (1) | 25% (8) | – | 80% (5) | 100% (2) | 100% (2) | 88% (8) | – |
| hybrid2+rerun | 100% (1) | 75% (8) | – | 100% (5) | 100% (2) | 100% (2) | 100% (8) | – |

## Accuracy by question type (automatic)

| System | fact | multihop | global | station | unanswerable | multilingual | suitability | route |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| hybrid2 | 100% (1) | 88% (8) | – | 100% (5) | 100% (2) | 100% (2) | 100% (8) | – |
| hybrid2+h2_nofacts | 100% (1) | 75% (8) | – | 100% (5) | 100% (2) | 100% (2) | 75% (8) | – |
| hybrid2+h2_nograph | 0% (1) | 12% (8) | – | 60% (5) | 100% (2) | 100% (2) | 100% (8) | – |
| hybrid2+rerun | 100% (1) | 88% (8) | – | 100% (5) | 100% (2) | 100% (2) | 100% (8) | – |

## Ablation and paired comparisons (same questions)

By hand: share fully right. McNemar: exact two-sided test on the questions that only one of the two got fully right (hand labels).

| Base → compared | Questions | Accuracy | Recall | Median s | By hand | Only base right | Only compared right | McNemar p |
| --- | ---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: |
| hybrid2+rerun → hybrid2+h2_nofacts | 26 | 96% → 85% | 98% → 92% | 139 → 119 | 92% → 81% | 4 | 1 | 0.375 |
| hybrid2+rerun → hybrid2+h2_nograph | 26 | 96% → 62% | 98% → 80% | 139 → 29 | 92% → 65% | 7 | 0 | 0.016 |
| hybrid2 → hybrid2+rerun | 26 | 96% → 96% | 98% → 98% | 130 → 139 | 92% → 92% | 0 | 0 | 1.000 |

## Per question

✓ right, ◐ partly, ✗ wrong, – not run (by hand where checked, otherwise by key facts)

| Question | hybrid2 | hybrid2+h2_nofacts | hybrid2+h2_nograph | hybrid2+rerun |
| --- | :---: | :---: | :---: | :---: |
| F10 | ✓ | ✓ | ✗ | ✓ |
| M01 | ✓ | ✓ | ◐ | ✓ |
| M02 | ✓ | ✓ | ◐ | ✓ |
| M03 | ✓ | ◐ | ✓ | ✓ |
| M04 | ◐ | ◐ | ✗ | ◐ |
| M05 | ✓ | ✓ | ✗ | ✓ |
| M06 | ✓ | ✓ | ✓ | ✓ |
| M11 | ◐ | ✓ | ✗ | ◐ |
| M12 | ✓ | ✓ | ✗ | ✓ |
| S01 | ✓ | ◐ | ✓ | ✓ |
| S02 | ✓ | ✓ | ✓ | ✓ |
| S03 | ✓ | ✓ | ◐ | ✓ |
| S04 | ✓ | ✓ | ✓ | ✓ |
| S06 | ✓ | ✓ | ✓ | ✓ |
| U02 | ✓ | ✓ | ✓ | ✓ |
| U03 | ✓ | ✓ | ✓ | ✓ |
| L02 | ✓ | ✓ | ✓ | ✓ |
| L03 | ✓ | ✓ | ✓ | ✓ |
| R01 | ✓ | ✓ | ✓ | ✓ |
| R02 | ✓ | ✓ | ✓ | ✓ |
| R03 | ✓ | ✓ | ✓ | ✓ |
| R04 | ✓ | ✓ | ✓ | ✓ |
| R05 | ✓ | ◐ | ✓ | ✓ |
| R06 | ✓ | ✗ | ✓ | ✓ |
| R07 | ✓ | ✓ | ◐ | ✓ |
| R08 | ✓ | ✓ | ✓ | ✓ |

Accuracy counts answerable questions with every key fact present and unanswerable questions answered with 'not in the data'. Key facts are matched as text (case, hyphens, thousands separators and NT$ spellings normalised), so check a sample by hand with `--show`.
