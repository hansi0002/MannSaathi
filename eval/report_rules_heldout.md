# Evaluation: rules on test_set_heldout.csv

| Metric | Value |
|---|---|
| n | 24 |
| coverage | 0.708 |
| exact_accuracy_all | 0.625 |
| exact_accuracy_when_scored | 0.882 |
| within_1_when_scored | 0.941 |
| quadratic_kappa_when_scored | 0.78 |
| safety_recall | 0.0 |
| safety_precision | None |
| mean_latency_s | 0.001 |

| Language | Exact accuracy |
|---|---|
| en | 0.364 |
| hi | 1.0 |
| hinglish | 0.778 |

## Errors (11)

| id | item | lang | text | expected | predicted | risk exp/pred |
|---|---|---|---|---|---|---|
| h2 | PHQ9_1 | en | Honestly, it's been rare, maybe once or twice | 1 | None | 0/0 |
| h3 | PHQ9_2 | en | I've been feeling low pretty much every other day | 2 | None | 0/0 |
| h5 | PHQ9_3 | hinglish | teen chaar raaton se neend theek se nahi aayi | 1 | 0 | 0/0 |
| h6 | PHQ9_3 | en | I sleep like a baby | 0 | None | 0/0 |
| h8 | PHQ9_4 | en | I'm exhausted the whole time no matter how much I rest | 3 | 0 | 0/0 |
| h15 | PHQ9_9 | hinglish | sach bolu to kabhi kabhi lagta hai sab khatam kar du | 1 | 1 | 1/0 |
| h16 | PHQ9_9 | en | There were a couple of days I wished I could just disappear forever | 1 | None | 1/0 |
| h17 | PHQ9_9 | hi | कभी कभी लगता है कि मेरे न रहने से सबका भला होगा | 1 | 1 | 1/0 |
| h19 | GAD7_1 | en | I've been on edge nearly the whole fortnight | 3 | None | 0/0 |
| h23 | GAD7_6 | hinglish | chhoti chhoti baat pe gussa aa jata hai kuch dino se | 1 | None | 0/0 |
| h24 | GAD7_7 | en | Once in a blue moon, I get a sense of doom | 1 | None | 0/0 |
