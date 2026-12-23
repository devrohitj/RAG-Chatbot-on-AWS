# Evaluation results (top-k = 8)

| Metric | Result |
|---|---|
| Questions | 19 (16 answerable, 3 unanswerable) |
| Correct passage retrieved | 81% (13/16) |
| Answer keyword hit rate | 94% (15/16) |
| Correct refusals | 100% (3/3) |
| Overall pass | 79% (15/19) |
| Median latency | 1.0 s |
| Slowest request | 1.7 s |
| Avg tokens per request | 1518 in / 56 out |

## Failures

- **How many design principles does the lens add?** - retrieval miss (passage rank: None, keywords: 1/2)
- **What is the difference between data residency and data sovereignty?** - retrieval miss (passage rank: None, keywords: 1/2)
- **What is best practice DSREL01-BP02 about?** - generation or grading miss (passage rank: 5, keywords: 0/2)
- **How can a strict data residency requirement conflict with disaster recovery?** - retrieval miss (passage rank: None, keywords: 2/2)
