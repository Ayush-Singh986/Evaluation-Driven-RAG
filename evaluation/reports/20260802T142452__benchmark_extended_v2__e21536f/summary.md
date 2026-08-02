# 20260802T142452__benchmark_extended_v2__e21536f

Dataset `benchmark_extended_v2`, commit `e21536f`

| Metric | Naive | Hybrid | + GPT-4o-mini rerank | + Cohere rerank |
| --- | --- | --- | --- | --- |
| Recall@5 | 0.590 | 0.658 | **0.785** | 0.764 |
| MRR | 0.597 | 0.668 | **0.810** | 0.744 |
| Faithfulness | 0.833 | 0.872 | **0.890** | 0.875 |
| Answer relevancy | 0.645 | 0.677 | 0.693 | **0.713** |
| Context precision | 0.730 | 0.760 | **0.850** | 0.846 |
| Context recall | 0.848 | 0.912 | 0.936 | **0.944** |
| Latency (ms) | **2243** | 3094 | 5340 | 3344 |
| Cost / query | **US$0.000206** | US$0.000218 | US$0.000878 | US$0.002219 |

RAGAS metrics are averaged over the questions scored in every pipeline: faithfulness 94, answer_relevancy 100, context_precision 100, context_recall 100.

Judge `gpt-4o-mini`: 7437 calls, 7,861,120 prompt + 641,403 completion tokens, US$1.5647.
