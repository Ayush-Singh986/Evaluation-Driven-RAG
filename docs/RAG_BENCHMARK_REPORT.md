# Informe técnico — Benchmark RAG de 100 preguntas

> Cuatro estrategias de retrieval sobre el mismo corpus, los mismos embeddings y el
> mismo generador, medidas con 100 preguntas. El objetivo no fue demostrar que un
> pipeline gana: fue **medir dónde gana cada uno y a qué precio**.

Run: `20260802T142452__benchmark_extended_v2__e21536f` · Dataset:
`benchmark_extended_v2` · Corpus: `NIST.CSWP.29.pdf` (NIST Cybersecurity Framework 2.0)

---

## 1. Resumen ejecutivo

- **`rerank_llm` (gpt-4o-mini como reranker) es el pipeline globalmente superior**:
  gana 4 de 6 métricas de calidad (Recall@5 0.785, MRR 0.810, Faithfulness 0.890,
  Context precision 0.850).
- **Cohere gana 2 métricas** — Answer relevancy (0.713) y Context recall (0.944) — y
  domina la categoría `multi_hop`, donde supera a GPT en retrieval y en todo el bloque
  de contexto. Es 2.5× más caro por consulta que el reranker LLM.
- **Hybrid tiene la mejor relación coste/beneficio sin reranking**: Recall@5 0.658 a
  solo +6 % de coste sobre el baseline.
- **Naive solo gana en coste (US$0.000206/consulta) y latencia (2 243 ms)** — el
  pipeline más barato y rápido, y el peor en calidad.
- **Ningún pipeline es universalmente superior.** El resultado central del benchmark
  es que retrieval de mayor calidad compra fundamentación, no corrección: Answer
  relevancy apenas se mueve (0.645 → 0.713) contra una diferencia de 10× en coste
  entre el pipeline más barato y el más caro.
- Coste total del benchmark: **US$0.352 en pipelines** + **US$1.565 del juez RAGAS**
  (7 437 llamadas). Presupuesto consumido del proyecto: ~US$2.10 de US$5.

## 2. Arquitectura evaluada

| Pipeline | Retrieval | Coste/query | Latencia media |
| --- | --- | --- | --- |
| **Naive** | Similitud coseno pura (`match_documents`) | US$0.000206 | 2 243 ms |
| **Hybrid** | Vectorial + full-text de Postgres, fusionados por Reciprocal Rank Fusion | US$0.000218 | 3 094 ms |
| **+ GPT-4o-mini rerank** | 20 candidatos híbridos puntuados listwise por `gpt-4o-mini`, top-5 | US$0.000878 | 5 340 ms |
| **+ Cohere rerank** | Los mismos 20 candidatos, puntuados por `rerank-v3.5` | US$0.002219 | 3 344 ms |

Constantes en los cuatro pipelines: embeddings `text-embedding-3-small` (1536
dimensiones), generador `gpt-4o-mini` (temperatura 0), top-5 de contexto, prompt
**byte-idéntico**. La única variable es el retrieval.

Orquestación: n8n (instancia dedicada en `127.0.0.1:5681`). Almacenamiento: Supabase
(Postgres + pgvector, 92 chunks de ~1000 caracteres con solape de 150). Workflows
exportados en `workflows/` (03–08).

## 3. Metodología del benchmark

- **Corridas versionadas**: cada ejecución genera su propio `run_id` y directorio bajo
  `evaluation/reports/`, con `manifest.json` que fija dataset, labels, huella del
  corpus, commit de git y costos. Nada se sobrescribe.
- **Retrieval determinista y gratuito**: Recall@5 y MRR se computan contra juicios
  humanos de relevancia (`relevance_labels_v2.json`, 100 preguntas etiquetadas a mano),
  sin LLM.
- **RAGAS con `gpt-4o-mini` como juez** (el mismo modelo que genera): faithfulness,
  answer relevancy, context precision y context recall, con contabilidad exacta de
  tokens y coste del juez por sesión.
- **Robustez**: los pipelines son resumibles (`--resume` rellena solo pares faltantes);
  el juez se re-ejecuta en modo *refill* (solo pares incompletos) para sobrevivir
  límites de tasa; cada resultado se persiste atómicamente antes de imprimir.
- Coste controlado: presupuesto US$5 con límite duro; solo se procesó
  `NIST.CSWP.29.pdf`.

Reproducción completa en la sección 13.

## 4. Dataset de 100 preguntas

`benchmark_extended_v2` (Q1–Q100). Las 10 primeras son idénticas al benchmark v1 por
construcción (comparabilidad directa); las 90 restantes son nuevas, generadas por
`evaluation/build_v2.py` y validadas por `evaluation/validate_dataset.py`.

Distribución de dificultad: **24 fáciles, 47 medias, 29 difíciles**.

## 5. Categorías evaluadas

| Categoría | n | Qué mide |
| --- | --- | --- |
| `factual_single_chunk` | 15 | La respuesta está en un único chunk |
| `multi_chunk` | 20 | La respuesta exige combinar varios chunks del mismo bloque |
| `multi_hop` | 15 | La respuesta exige encadenar información de secciones distintas |
| `table_lookup` | 15 | La respuesta está en tablas (Apéndice B del CSF) |
| `adversarial_retrieval` | 15 | Pasajes léxicamente cercanos pero factualmente irrelevantes |
| `ambiguous` | 10 | Preguntas con interpretaciones múltiples |
| `negative` | 10 | Ningún chunk del corpus responde la pregunta (debe devolverse "no hay") |

## 6. Métricas utilizadas

**Deterministas (retrieval, contra juicios humanos):**
- **Recall@5** — fracción de chunks relevantes en el top-5. Sin tope artificial: con
  más de 5 relevantes el techo es menor a 1 por construcción; compara pipelines, no
  preguntas. Indefinido en `negative` (conjunto relevante vacío) y excluido del
  promedio.
- **MRR** — inversa del rango del primer chunk relevante; 0 si ninguno se recuperó.

**Juzgadas por LLM (RAGAS, `gpt-4o-mini`):**
- **Faithfulness** — cuánto de la respuesta se sustenta en el contexto recuperado.
- **Answer relevancy** — cuánto responde la pregunta la respuesta (ignora el contexto).
- **Context precision** — si el contexto recuperado es el que la respuesta de referencia
  necesitaba.
- **Context recall** — si la respuesta de referencia está cubierta por el contexto.

**Operativas:**
- **Latencia** — tiempo total de la consulta, medido en el cliente. En Cohere incluye
  el salto de red al cross-encoder; la pausa anti-rate-limit (8 s) se aplica *entre*
  llamadas, nunca dentro de la ventana medida.
- **Coste por consulta** — tokens de OpenAI + unidades de búsqueda de Cohere a precio
  de lista (el trial de Cohere factura cero; reportarlo como gratis mentiría sobre el
  coste de producción).

## 7. Comparación de los cuatro pipelines — tabla completa

| Métrica | Naive | Hybrid | + GPT-4o-mini | + Cohere |
| --- | --- | --- | --- | --- |
| **Recall@5** | 0.590 | 0.658 | **0.785** | 0.764 |
| **MRR** | 0.597 | 0.668 | **0.810** | 0.744 |
| **Faithfulness** (n=94) | 0.833 | 0.872 | **0.890** | 0.875 |
| **Answer relevancy** | 0.645 | 0.677 | 0.693 | **0.713** |
| **Context precision** | 0.730 | 0.760 | **0.850** | 0.846 |
| **Context recall** | 0.848 | 0.912 | 0.936 | **0.944** |
| **Latencia (ms)** | **2 243** | 3 094 | 5 340 | 3 344 |
| **Coste / consulta** | **US$0.000206** | US$0.000218 | US$0.000878 | US$0.002219 |
| Coste total (100 preguntas) | US$0.0206 | US$0.0218 | US$0.0878 | US$0.2219 |

RAGAS se promedia sobre las preguntas puntuadas en los cuatro pipelines
(faithfulness n=94; las demás n=100). El juez falló 10 evaluaciones
(`IncompleteOutputException`), todas en faithfulness, concentradas en respuestas de
referencia largas (Q8, Q71, Q75, Q67, Q10, Q30).

![Recall@5 y MRR por pipeline](assets/recall_mrr.svg)

## 8. Análisis de ganadores

| Métrica | Ganador | Segundo | Lectura |
| --- | --- | --- | --- |
| Recall@5 | LLM rerank (0.785) | Cohere (0.764) | GPT encuentra mejor los chunks que un humano señalaría |
| MRR | LLM rerank (0.810) | Hybrid (0.668) | El chunk relevante llega antes con GPT; la ventaja sobre Cohere es +0.066 |
| Faithfulness | LLM rerank (0.890) | Cohere (0.875) | El contexto de GPT fundamenta respuestas más fieles |
| Answer relevancy | Cohere (0.713) | LLM (0.693) | Respuestas más pertinentes; la métrica más plana del cuadro |
| Context precision | LLM rerank (0.850) | Cohere (0.846) | Empate técnico: 0.004 de diferencia |
| Context recall | Cohere (0.944) | LLM (0.936) | El contexto de Cohere cubre más de la respuesta de referencia |
| Latencia | Naive (2 243 ms) | Hybrid (3 094 ms) | Cohere es 1.6× más rápido que GPT pese al salto de red |
| Coste | Naive (US$0.000206) | Hybrid (US$0.000218) | Rerank LLM 4.3×, Cohere 10.8× el baseline |

**El reranker LLM es el pipeline a elegir por defecto**: gana las dos métricas de
retrieval humano con margen sólido y las dos métricas de fundamentación clave, al
tercio del coste de Cohere.

## 9. Casos donde GPT gana

| Categoría | Métrica | GPT | Cohere |
| --- | --- | --- | --- |
| `adversarial_retrieval` | Recall@5 | **0.844** | 0.772 |
| `adversarial_retrieval` | Faithfulness | **0.946** | 0.918 |
| `adversarial_retrieval` | Context recall | **0.911** | 0.867 |
| `ambiguous` | Faithfulness | **0.981** | 0.874 |
| `ambiguous` | Recall@5 | **0.548** | 0.535 |
| `factual_single_chunk` | MRR | **1.000** (=) | 1.000 (=) |
| `multi_chunk` | Recall@5 | **0.758** | 0.702 |
| `multi_chunk` | MRR | **0.975** | 0.696 |
| `multi_hop` | Recall@5 | 0.603 | **0.719** |
| `table_lookup` | Recall@5 | **0.920** | 0.833 |
| `table_lookup` | MRR | **0.800** | 0.680 |
| `table_lookup` | Context recall | **0.950** | 0.883 |

Patrón: **GPT es superior donde el reto es discriminar** (adversarial), **ordenar**
(multi_chunk, donde Cohere cae a MRR 0.696) y **extraer de tablas**. La categoría
`factual_single_chunk` es empate técnico en casi todo: los cuatro pipelines recuperan
el chunk correcto casi siempre (Recall@5 0.933–0.967).

## 10. Casos donde Cohere gana

| Categoría | Métrica | Cohere | GPT |
| --- | --- | --- | --- |
| `multi_hop` | Recall@5 | **0.719** | 0.603 |
| `multi_hop` | MRR | **0.867** | 0.822 |
| `multi_hop` | Context precision | **0.966** | 0.949 |
| `multi_hop` | Context recall | **0.978** | 0.922 |
| `multi_hop` | Answer relevancy | **0.742** | 0.716 |
| `multi_chunk` | Context recall | **0.988** | 0.929 |
| `table_lookup` | Faithfulness | **0.831** | 0.772 |
| `table_lookup` | Answer relevancy | **0.794** | 0.785 |
| Global | Answer relevancy | **0.713** | 0.693 |
| Global | Context recall | **0.944** | 0.936 |

Patrón: **Cohere gana donde la relevancia es de composición** — `multi_hop`, que exige
encadenar pasajes de secciones distintas. El cross-encoder (relevancia puntual entre
pregunta y pasaje) capta mejor la utilidad de un pasaje *para la respuesta* que la
puntuación listwise de `gpt-4o-mini`. Cohere además produce el contexto más denso
(context recall global 0.944, y 1.000 en `factual_single_chunk` y en `negative` por
trivialidad del juicio — ver limitaciones).

![Recall@5 por categoría](assets/by_category.svg)

## 11. Análisis coste/calidad

![Calidad vs coste](assets/quality_vs_cost.svg) ![Latencia vs calidad](assets/latency_vs_quality.svg)

- **Naive** es 10.8× más barato que Cohere y 4.3× que el reranker LLM. Su calidad es
  la peor, pero sus respuestas aquí rara vez fueron incorrectas — solo menos
  fundamentadas.
- **Hybrid** es la compra más racional sin reranking: +0.068 de Recall@5 sobre naive
  por +6 % de coste y +38 % de latencia. Mejora casi gratis.
- **El reranker LLM es el mejor punto calidad/coste**: 4× el coste de hybrid para
  +0.127 de Recall@5, +0.142 de MRR, +0.118 de context precision. La primera fila
  garantizada del MRR es lo que se paga.
- **Cohere es la opción cara y especializada**: 10× el coste de hybrid para ganar
  solo answer relevancy (+0.020) y context recall (+0.008) sobre GPT, pero con
  ventaja real en `multi_hop` y 1.6× menos latencia que el reranker LLM.
- **La relación calidad/coste no es lineal y el "mejor" depende del caso de uso**:
  citas auditables → reranker LLM; respuestas completas con latencia acotada →
  Cohere; presupuesto ajustado → hybrid.

### Dificultad

| Dificultad | Naive | Hybrid | + GPT-4o-mini | + Cohere |
| --- | --- | --- | --- | --- |
| Fácil (n=24) | 0.925 | 0.925 | **0.975** | 0.925 |
| Media (n=47) | 0.508 | 0.564 | **0.720** | 0.721 |
| Difícil (n=29) | 0.474 | 0.607 | **0.746** | 0.714 |

Todos los pipelines degradan con la dificultad; la ventaja de los rerankers crece con
ella (fácil +0.05, difícil +0.27 sobre naive).

### Cambio respecto al benchmark v1 (10 preguntas)

| Métrica | Naive (v1→v2) | Hybrid (v1→v2) | LLM (v1→v2) | Cohere (v1→v2) |
| --- | --- | --- | --- | --- |
| Recall@5 | .430→.590 | .488→.658 | .704→.785 | .615→.764 |
| MRR | .817→.597 | .800→.668 | 1.000→.810 | .950→.744 |
| Faithfulness | .806→.833 | .886→.872 | .946→.890 | .919→.875 |
| Answer relevancy | .823→.645 | .814→.677 | .821→.693 | .825→.713 |
| Context precision | .884→.730 | .968→.760 | .936→.850 | .989→.846 |
| Context recall | .870→.848 | .980→.912 | .935→.936 | 1.000→.944 |

Lectura: los valores absolutos bajan porque 100 preguntas son más duras que 10 (el
MRR de v1 era en parte suerte de set pequeño). El **orden de ganadores se mantiene en
retrieval** (GPT > Cohere > hybrid > naive). Pero el patrón de v1 "GPT mejor
retrieval, Cohere mejor contexto" **se diluye**: Cohere conserva context recall y
answer relevancy, y **pierde context precision** (0.989 → 0.846), que ahora gana GPT.
La brecha de Recall@5 entre rerankers se acorta (v1: +0.089; v2: +0.021).

## 12. Limitaciones

- **Juez LLM**. `gpt-4o-mini` califica respuestas que el mismo modelo generó en tres
  de los cuatro pipelines: un juez indulgente. Faithfulness es un piso contra el
  desvarío evidente, no un veredicto independiente. Un juez de otra familia cambiaría
  la confianza en las métricas RAGAS más que cualquier mejora al retrieval.
- **Preguntas `negative` (10)**. Ningún pipeline sabe devolver "no hay": todos
  devuelven 5 chunks (MRR 0.000 en los cuatro) y el context precision se hunde
  (~0.09–0.14), que es lo correcto. El context recall alto (~0.9–1.0) en esta
  categoría es un **artefacto del juez**: la respuesta de referencia ("no existe
  información") se considera cubierta trivialmente. Recall@5 es indefinido aquí y se
  excluye del promedio (n=90).
- **Tamaño del benchmark**. 100 preguntas sobre **un solo documento de 92 chunks**.
  Las brechas grandes (Recall@5, MRR, coste) son confiables; diferencias de ~0.01–0.02
  (context precision GPT vs Cohere) no lo son. El resultado no debe generalizarse a
  otros corpus ni dominios.
- **Variabilidad RAGAS**. El juez falló 10 evaluaciones de faithfulness (salida
  truncada, respuestas de referencia largas) → n=94 en lugar de 100. La media de
  "todas las preguntas" de cada pipeline difiere hasta 0.006 de la común, y el reporte
  usa la común para comparar honestamente.
- **Juicios de relevancia subjetivos**. Las etiquetas de chunks relevantes son de una
  sola persona; la categoría `ambiguous` tiene la varianza más alta entre pipelines.
- **Cohere bajo trial key** (10 llamadas/minuto): throttled a 1 consulta cada 8 s. La
  latencia medida no incluye la pausa, pero una clave de producción puede comportarse
  distinto bajo carga.
- **El reranker LLM no es determinista** entre ejecuciones (temperatura del rerank):
  los valores de v1 y v2 no son exactamente comparables entre sí por esta razón.

## 13. Reproducción

```powershell
# 1) Correr los 4 pipelines sobre las 100 preguntas (o reanudar un run existente)
python -m evaluation.runners.pipelines --dataset benchmark_extended_v2 --pipelines all
#    o, para completar un run interrumpido:
#    python -m evaluation.runners.pipelines --resume <run_id> --dataset benchmark_extended_v2

# 2) Métricas deterministas de retrieval (Recall@5, MRR)
python -m evaluation.metrics.retrieval <run_id>

# 3) Métricas RAGAS (juez gpt-4o-mini; refill de pares incompletos)
.\evaluation\score.ps1 <run_id> --concurrency 4

# 4) Reportes (summary.json / summary.csv / summary.md)
python -m evaluation.exports.report <run_id>

# 5) Gráficos (SVG sin dependencias)
python -m evaluation.exports.charts <run_id>
```

Resultados del run de este informe: `evaluation/reports/20260802T142452__benchmark_extended_v2__e21536f/`.

## 14. Conclusión

No hay pipeline universalmente superior, y el benchmark lo demuestra con números, no
con anécdotas. El reranker LLM es la mejor elección por defecto (mejor retrieval
humano, mejor fundamentación, coste medio); Cohere es una herramienta especializada
en composición multi-paso y completitud de contexto a un precio 2.5× mayor; hybrid es
la mejora casi gratis; naive es lo más barato que funciona. **La lección más honesta
del benchmark es que una mejor recuperación compra respuestas mejor fundamentadas,
no respuestas más correctas** — y que decidir un pipeline es decidir qué se está
comprando.
