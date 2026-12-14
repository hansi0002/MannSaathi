# Retrieval evaluation

34 questions (en / hi / hinglish), knowledge base on Qdrant, dense model `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`.

| Mode | Hit@1 | Hit@3 | Hit@5 | MRR@5 | Latency (ms/query) |
|---|---|---|---|---|---|
| sparse | 0.794 | 0.882 | 0.912 | 0.841 | 3.8 |
| dense | 0.618 | 0.824 | 0.853 | 0.703 | 37.3 |
| hybrid | 0.765 | 0.941 | 0.941 | 0.853 | 49.8 |

Hit@1 by language:

| Mode | en | hi | hinglish |
|---|---|---|---|
| sparse | 0.8 | 0.667 | 0.875 |
| dense | 0.75 | 0.667 | 0.25 |
| hybrid | 0.75 | 0.667 | 0.875 |

## Hybrid misses (not ranked first)

| id | question | expected | rank | got |
|---|---|---|---|---|
| 13 | ध्यान लगाने वाले सवाल का मतलब क्या है? | Trouble concentrating | 2 | Worrying / chinta / ghabrahat / चिंता / घबराहट |
| 16 | Where can I get treated for depression near me? | Where can I get treatment | 2 | Is it treatable / ilaaj ho sakta hai / क्या इलाज संभव है |
| 18 | How is depression different from just feeling sad? | What is depression | 2 | Myths / galat dharnaayein / ग़लत धारणाएँ |
| 21 | क्या बदन दर्द भी डिप्रेशन का लक्षण हो सकता है? | Common signs | 2 | Myths / galat dharnaayein / ग़लत धारणाएँ |
| 22 | Why do people get depressed? | Causes | None | Is it treatable / ilaaj ho sakta hai / क्या इलाज संभव है |
| 23 | Is having depression a sign of weakness? | Is it common | 2 | Myths / galat dharnaayein / ग़लत धारणाएँ |
| 24 | Can depression be cured? | Is it treatable | 2 | What is depression / depression kya hai / डिप्रेशन क्या है |
| 25 | kya main theek ho jaunga | Is it treatable | None | Causes / kyun hota hai / कारण |
