# imported__benchmark_v1__eval-frozen

Dataset `benchmark_v1`  ·  **imported run**

| Metric | Naive | Hybrid | + GPT-4o-mini rerank | + Cohere rerank |
| --- | --- | --- | --- | --- |
| Recall@5 | 0.430 | 0.488 | **0.704** | 0.615 |
| MRR | 0.817 | 0.800 | **1.000** | 0.950 |
| Faithfulness | 0.806 | 0.886 | **0.946** | 0.919 |
| Answer relevancy | 0.823 | 0.814 | 0.821 | **0.825** |
| Context precision | 0.884 | 0.968 | 0.936 | **0.989** |
| Context recall | 0.870 | 0.980 | 0.935 | **1.000** |
| Latency (ms) | 3676 | **3324** | 6496 | 5286 |
| Cost / query | **US$0.000250** | US$0.000269 | US$0.000930 | US$0.002272 |

RAGAS metrics are averaged over the questions scored in every pipeline: faithfulness 8, answer_relevancy 10, context_precision 10, context_recall 10.

Judge `gpt-4o-mini`: 130 calls, 151,090 prompt + 15,666 completion tokens, US$0.0321.
