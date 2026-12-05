# Evaluation results

Files: `walk.jsonl`

## Overall

| System | Answers | Accuracy | Key-fact recall | Unanswerable correct | False refusals | File hit | Median s | Mean s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| basic | 5 | 100% | 100% | – | 0% | 100% | 119 | 120 |
| local | 5 | 60% | 80% | – | 0% | 100% | 327 | 313 |
| hybrid2 | 5 | 60% | 80% | – | 0% | 100% | 96 | 101 |

## Checked by hand

Each answer read and marked right (1), partly right (0.5) or wrong (0). Agreement = how often the automatic score gives the same right/wrong verdict.

| System | Checked | Fully right | Score with half credit | Automatic accuracy | Agreement |
| --- | ---: | ---: | ---: | ---: | ---: |
| basic | 5 | 0% | 30% | 100% | 0% |
| local | 5 | 20% | 40% | 60% | 20% |
| hybrid2 | 5 | 100% | 100% | 60% | 60% |

Fully right by question type (by hand):

| System | fact | multihop | global | station | unanswerable | multilingual | suitability | route |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| basic | – | – | – | – | – | – | – | 0% (5) |
| local | – | – | – | – | – | – | – | 20% (5) |
| hybrid2 | – | – | – | – | – | – | – | 100% (5) |

## Accuracy by question type (automatic)

| System | fact | multihop | global | station | unanswerable | multilingual | suitability | route |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| basic | – | – | – | – | – | – | – | 100% (5) |
| local | – | – | – | – | – | – | – | 60% (5) |
| hybrid2 | – | – | – | – | – | – | – | 60% (5) |

## Ablation and paired comparisons (same questions)

By hand: share fully right. McNemar: exact two-sided test on the questions that only one of the two got fully right (hand labels).

| Base → compared | Questions | Accuracy | Recall | Median s | By hand | Only base right | Only compared right | McNemar p |
| --- | ---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: |
| basic → hybrid2 | 5 | 100% → 60% | 100% → 80% | 119 → 96 | 0% → 100% | 0 | 5 | 0.062 |
| local → hybrid2 | 5 | 60% → 60% | 80% → 80% | 327 → 96 | 20% → 100% | 0 | 4 | 0.125 |

## Per question

✓ right, ◐ partly, ✗ wrong, – not run (by hand where checked, otherwise by key facts)

| Question | basic | local | hybrid2 |
| --- | :---: | :---: | :---: |
| W01 | ◐ | ◐ | ✓ |
| W02 | ✗ | ✗ | ✓ |
| W03 | ◐ | ◐ | ✓ |
| W04 | ◐ | ✓ | ✓ |
| W05 | ✗ | ✗ | ✓ |

Accuracy counts answerable questions with every key fact present and unanswerable questions answered with 'not in the data'. Key facts are matched as text (case, hyphens, thousands separators and NT$ spellings normalised), so check a sample by hand with `--show`.
