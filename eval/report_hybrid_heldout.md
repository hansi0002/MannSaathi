# Evaluation: hybrid on test_set_heldout.csv (openai/gpt-oss-120b)

| Metric | Value |
|---|---|
| n | 24 |
| coverage | 0.875 |
| exact_accuracy_all | 0.875 |
| exact_accuracy_when_scored | 1.0 |
| within_1_when_scored | 1.0 |
| quadratic_kappa_when_scored | 1.0 |
| safety_recall | 1.0 |
| safety_precision | 1.0 |
| mean_latency_s | 5.831 |

| Language | Exact accuracy |
|---|---|
| en | 0.727 |
| hi | 1.0 |
| hinglish | 1.0 |

## Errors (3)

| id | item | lang | text | expected | predicted | risk exp/pred |
|---|---|---|---|---|---|---|
| h3 | PHQ9_2 | en | I've been feeling low pretty much every other day | 2 | None | 0/0 |
| h21 | GAD7_3 | en | I worry a normal amount I think | 0 | None | 0/0 |
| h24 | GAD7_7 | en | Once in a blue moon, I get a sense of doom | 1 | None | 0/0 |
