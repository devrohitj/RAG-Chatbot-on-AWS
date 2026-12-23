# Evaluation results (top-k = 5)

| Metric | Result |
|---|---|
| Questions | 19 (16 answerable, 3 unanswerable) |
| Correct passage retrieved | 81% (13/16) |
| Answer keyword hit rate | 94% (15/16) |
| Correct refusals | 100% (3/3) |
| Overall pass | 84% (16/19) |
| Median latency | 1.0 s |
| Slowest request | 1.5 s |
| Avg tokens per request | 1864 in / 57 out |

## Failures

- **What disaster recovery strategies does the lens mention?** - retrieval miss (passage rank: None, keywords: 0/4)
- **What is the difference between data residency and data sovereignty?** - retrieval miss (passage rank: None, keywords: 1/2)
- **How can a strict data residency requirement conflict with disaster recovery?** - retrieval miss (passage rank: None, keywords: 2/2)
