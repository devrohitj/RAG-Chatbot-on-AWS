# Evaluation results (top-k = 5)

| Metric | Result |
|---|---|
| Questions | 19 (16 answerable, 3 unanswerable) |
| Correct passage retrieved | 75% (12/16) |
| Answer keyword hit rate | 88% (14/16) |
| Correct refusals | 100% (3/3) |
| Overall pass | 74% (14/19) |
| Median latency | 1.1 s |
| Slowest request | 2.1 s |
| Avg tokens per request | 934 in / 67 out |

## Failures

- **What are the five questions that define a sovereign workload?** - retrieval miss (passage rank: None, keywords: 5/5)
- **How many design principles does the lens add?** - retrieval miss (passage rank: None, keywords: 0/2)
- **What is the difference between data residency and data sovereignty?** - retrieval miss (passage rank: None, keywords: 1/2)
- **What is best practice DSREL01-BP02 about?** - generation or grading miss (passage rank: 5, keywords: 0/2)
- **How can a strict data residency requirement conflict with disaster recovery?** - retrieval miss (passage rank: None, keywords: 2/2)
