# Handoff — rag-engine

> Current state between sessions. Overwritten each block: reflects NOW, not history.

---

## Last block closed

**Bloque 3 (parte 2) — Cohere Rerank y comparación de los cuatro pipelines** — 2026-08-02

Workflow `08 — Query hybrid + Cohere rerank` (`nXGgOvTwYD0hdvn0`,
`POST /webhook/query-rerank-cohere`). Modelo **`rerank-v3.5`**, verificado con una única
llamada antes de construir nada. **HTTP directo a `api.cohere.com/v2/rerank`**, no el nodo
nativo de n8n: ese nodo es un sub-nodo `ai_reranker` que se ata al Vector Store node, y
usarlo implicaba volver al retrieval vectorial puro y abandonar el híbrido. Los 20
candidatos que ve Cohere son byte a byte los mismos que vio `gpt-4o-mini`.

| Métrica | Naive | Hybrid | + GPT-4o-mini | + Cohere |
| --- | --- | --- | --- | --- |
| Recall@5 | 0,430 | 0,488 | **0,704** | 0,615 |
| MRR | 0,817 | 0,800 | **1,000** | 0,950 |
| Faithfulness (n=8 común) | 0,806 | 0,886 | **0,946** | 0,919 |
| Answer relevancy | 0,823 | 0,814 | 0,821 | **0,825** |
| Context precision | 0,884 | 0,968 | 0,936 | **0,989** |
| Context recall | 0,870 | 0,980 | 0,935 | **1,000** |
| Latencia | 3.676 ms | **3.324 ms** | 6.496 ms | 5.286 ms |
| Costo/consulta | **US$0,000250** | US$0,000269 | US$0,000930 | US$0,002272 |

**Los tres casos abiertos, resueltos:**

1. **El glosario de la Q2: Cohere lo empeoró.** Del puesto 3 al **2** (0,934 contra 0,939
   del chunk correcto). Ese chunk *sí* define "CSF Tier" y nombra los cuatro, así que un
   cross-encoder de relevancia no se equivoca del todo — pero no hay forma de decirle
   "castigá entradas de glosario". Perder la instrucción es el costo de un reranker API.
2. **El chunk de GOVERN de la Q1: lo mantiene**, en el puesto 5 (GPT lo puso en el 3).
   Aun así el Recall@5 de la Q1 es mejor con Cohere (0,43 vs 0,29).
3. **Recall@5/MRR y RAGAS ahora apuntan en direcciones opuestas.** GPT gana las dos
   métricas de retrieval medidas contra juicios humanos; Cohere gana las dos de contexto
   juzgadas por LLM, con context recall **1,000**. No se contradicen: Recall@5 cuenta
   chunks marcados a mano, context recall pregunta si la respuesta de referencia está
   sustentada. Cohere devuelve menos chunks marcados pero más densos. En la Q6 saca 0,40
   de Recall@5 contra 1,00 de GPT y aun así 1,00 de context recall.

**Ninguno es uniformemente mejor.** GPT encuentra los chunks que un humano señalaría;
Cohere arma el contexto que sustenta la respuesta. Y Cohere es **más rápido** (5.286 vs
6.496 ms) pese al salto de red: un pase de cross-encoder cuesta menos que generar una
lista puntuada.

**Rate limit encontrado:** el trial key de Cohere permite 10 llamadas/minuto. La primera
corrida murió en la Q9 y Q10 con HTTP 500. `eval/run_pipelines.py` ahora throttlea este
pipeline a una pregunta cada 8 s, **entre** llamadas y nunca dentro de la ventana medida.

**Costo total de la evaluación: US$0,1834** (juez US$0,1281 en 520 llamadas; corridas de
pipeline US$0,0553, incluidas las 8 preguntas de la corrida descartada). Cohere: 13 search
units, facturadas a cero por ser trial; el costo/consulta las contabiliza a precio de
lista (US$2,00 / 1000 unidades) para no mentir sobre lo que cuesta en producción.

**Presupuesto: ~US$0,19 de US$5.**

<details><summary>Bloque 3 parte 1 — Rerank con gpt-4o-mini (cerrado)</summary>

Workflow `06 — Query hybrid + LLM rerank` (`TyNhLESJYL884v9x`,
`POST /webhook/query-rerank-llm`): 20 candidatos del híbrido, puntuados en una sola
llamada listwise, top 5 al generador. Retrieval idéntico al del workflow 04.

Harness completo en `eval/`: 10 preguntas, ground truth construido a mano desde los 92
chunks indexados, Recall@5 y MRR deterministas, y RAGAS con `gpt-4o-mini` de juez.
**Tabla comparativa completa y análisis en `docs/RESULTS.md`.**

| Métrica | Naive | Hybrid | + rerank LLM |
| --- | --- | --- | --- |
| Recall@5 | 0,430 | 0,488 | **0,704** |
| MRR | 0,817 | 0,800 | **1,000** |
| Faithfulness (n=8 común) | 0,806 | 0,886 | **0,946** |
| Answer relevancy | 0,823 | 0,814 | 0,821 |
| Context precision | 0,884 | **0,968** | 0,936 |
| Context recall | 0,870 | **0,980** | 0,935 |
| Latencia | 3.676 ms | **3.324 ms** | 6.496 ms |
| Costo/consulta | **US$0,000250** | US$0,000269 | US$0,000930 |

**El reranker no rankeaba en su primera versión.** Pidiendo la lista "ordenada por score
descendente", el modelo copiaba el orden de entrada (10-9-8-7-6 recto hacia abajo,
también con la lista invertida). Se arregló pidiendo scores en orden de entrada y
ordenando localmente. El knob `candidateOrder` quedó como test de regresión.

**Lo que mejoró:** Recall@5 +64 % sobre el baseline, MRR 1,000 (el chunk del puesto 1
siempre fue relevante en las 10 preguntas), faithfulness monótona creciente.

**Lo que empeoró:** el híbrido daña levemente el MRR (0,800 vs 0,817). Y el reranker
**pierde contra el híbrido** en las dos métricas de contexto de RAGAS (precision 0,936 vs
0,968; recall 0,935 vs 0,980): optimiza para el chunk que responde y a veces sacrifica
amplitud. **Answer relevancy es plana** (0,823 / 0,814 / 0,821) — mejor retrieval no
cambió lo que el generador dijo, solo cuán fundamentado estaba.

**Costo real de la evaluación: US$0,1105** (juez US$0,0960 con 448.809 tokens de prompt,
47.665 de completion y 390 llamadas; corridas de pipeline US$0,0145). Estimado previo:
~US$0,16.

**Limitaciones abiertas:** el juez es el mismo modelo que genera (juez indulgente);
faithfulness falló por `IncompleteOutputException` en 4 de 30 pares (Q8 en los tres, Q10
en el reranker), por lo que la media se reporta sobre las 8 preguntas comunes; 10
preguntas es poco; el chunk de glosario de la Q2 **sigue** en el puesto 3 tras el rerank.

</details>

<details><summary>Bloque 2 — Búsqueda híbrida (cerrado)</summary>

`match_documents_hybrid` fusiona la lista vectorial y la léxica por Reciprocal Rank
Fusion. Workflow `04 — Query hybrid` (`KSIgY2wCdJuTNwRb`), webhook
`POST /webhook/query-hybrid`. Mismo prompt, mismo modelo, misma temperatura y mismo
top-k que el baseline: lo único que cambia es el retrieval. Cuadro completo en
`docs/RESULTS.md`.

**El primer intento (`sql/002`) salió peor que el baseline.** `websearch_to_tsquery` une
los términos con AND; la pregunta 2 quedó como una conjunción de nueve lexemas que
satisfacía **un solo** chunk de 92. RRF fusionó una lista de 1 contra una de 30, esa fila
cobró `1/61` por ser primera de su lista y un chunk de glosario se llevó el puesto 1.
`sql/003` reconstruye el tsquery con OR (`rag_or_tsquery`) y deja la precisión en
`ts_rank`. Filas léxicas recuperadas: **1 → 90** (Q2) y **86** (Q1), sobre 92.

**Lo que arregló:** la línea del índice de contenidos desapareció del top 5 de la Q2.
Estaba en posición 2 del vector; el léxico la hundió porque un titular de tres líneas no
tiene densidad de lexemas, y la fusión la expulsó.

**Lo que no arregló, y hay que decirlo:** la Q1 empeoró. Los dos chunks específicos de
GOVERN se cayeron y los reemplazó portada genérica que puntúa alto en "NIST Cybersecurity
Framework" — texto que comparte todo el documento. La respuesta sigue siendo correcta
pero más pobre. Y en la Q2 el chunk de glosario aguanta en el puesto 3: es legítimamente
top-1 por `ts_rank` sin ser una respuesta.

**Este es el caso que debe resolver el reranker (Bloque 3).** RRF solo reordena lo que los
dos recuperadores ya sacaron; no tiene noción de si un pasaje *responde* la pregunta. El
glosario de la Q2 y la dilución de la Q1 son la vara concreta contra la que se mide el
Bloque 3.

También quedó `05 — Retrieval diagnostic` (`AvoKxi2Ix2UA8aH1`,
`POST /webhook/retrieval-diagnostic`): corre solo el retrieval, sin generación, y reporta
cuántas filas aportó cada recuperador. Cuesta un embedding por consulta.

</details>

<details><summary>Bloque 1c — Baseline naive (cerrado)</summary>

Flujo de consulta completo: pregunta → embedding → `match_documents` (similitud coseno
pura) → `gpt-4o-mini` → respuesta citada. Workflow `03 — Query naive (baseline)`
(`QVR7yfhAQ2ib7Le9`), webhook `POST /webhook/query-naive`, activo.

Dos preguntas reales sobre el CSF, ambas respondidas correctamente y con citas al
documento. Evidencia completa —chunks recuperados con su similitud, respuestas y
tokens— en **`docs/RESULTS.md`**. Costo del bloque: **US$0,00057** (tokens reales, no
estimados: la generación va por HTTP Request crudo para que la respuesta traiga `usage`).

El baseline ya expone su propio límite: en la pregunta 2 el rank 2 es una línea del
índice de contenidos. El coseno no distingue un titular de una definición. Ese es el
número a batir.

</details>

<details><summary>Bloque 1b — Ingesta (cerrado)</summary>

Corpus en Supabase: **92 chunks** de `NIST.CSWP.29.pdf`, embeddings de 1536 dimensiones.

| Métrica                       | Valor                    |
| ----------------------------- | ------------------------ |
| Texto extraído del PDF        | 68.370 caracteres        |
| Chunks insertados             | **92**                   |
| Caracteres por chunk          | min 169 · media 812 · max 1000 |
| Total almacenado              | 74.732 caracteres (incluye el solape de 150) |
| Dimensiones del embedding     | 1536                     |

Chunk de ejemplo (fila 2), con su metadata:

```
"The NIST Cybersecurity Framework (CSF) 2.0 / NIST CSWP 29 / February 26, 2024 /
 Abstract — The NIST Cybersecurity Framework (CSF) 2.0 provides guidance to industry,
 government agencies, and other organizations to manage cybersecurity risks..."

metadata: { source: "NIST.CSWP.29.pdf",
            title:  "NIST Cybersecurity Framework 2.0",
            loc:    { lines: { from: 7, to: 23 } },
            blobType: "text/plain" }
```

### Costo

Embeddings `text-embedding-3-small`, US$0,020 por 1M tokens.

| Concepto                              | Caracteres | Tokens (est.) | Costo (est.) |
| ------------------------------------- | ---------- | ------------- | ------------ |
| Ingesta buena (92 chunks)             | 74.732     | ~18.700       | ~US$0,00037  |
| Dos intentos fallidos (374 fragmentos)| ~37.000    | ~9.300        | ~US$0,00019  |
| **Total del bloque**                  |            | **~28.000**   | **~US$0,0006** |

Tokens estimados a 4 caracteres/token: la API de embeddings no devuelve `usage` a
través del nodo de n8n. El costo real es inferior a un milésimo del presupuesto.

### Workflows (todos activos, `workflows/` en el repo)

| Id n8n             | Nombre                    | Webhook                     |
| ------------------ | ------------------------- | --------------------------- |
| `Vb7fosuahw69zcvD` | 01 — Ingest NIST CSF 2.0  | `POST /webhook/ingest-nist-csf` |
| `W0mkQCsamYoyEy7x` | 02 — Verify ingestion     | `POST /webhook/verify-ingestion` |
| (reset)            | 00 — Reset documents table| `POST /webhook/reset-documents` |

`00` vacía la tabla; existe para poder repetir una ingesta sin duplicar chunks.

### Cuatro fallos resueltos en el camino

1. **`Read PDF` bloqueado.** n8n restringe el acceso a disco por allowlist. La variable
   es `N8N_RESTRICT_FILE_ACCESS_TO` (probé antes `N8N_ALLOWED_FILESYSTEM_PATHS`, que no
   existe). Fijada a `/data/docs` — allowlist estrecha, no se desactiva la protección.
2. **`dataType: "text"` no existe** en el Default Data Loader: solo acepta `json` o
   `binary`. Con el valor inválido caía al modo por defecto (`allInputData`) y partía el
   item por líneas → 187 fragmentos de 99 caracteres de media. La configuración correcta
   es `dataType: json` + `jsonMode: expressionData` + `jsonData: {{ $json.text }}`.
3. **Task runner agotado a los 300 s.** El nodo de lectura corría una vez **por chunk**
   (187 veces), cada una leyendo la tabla entera con 1536 floats por fila. Se arregla con
   `executeOnce: true` en ese nodo.
4. **`executeOnce` en el nodo Code** lo limita al primer item, y reportaba
   `rowCount: 1` con 92 filas en la tabla. Va solo en el nodo de lectura, nunca en el
   que agrega.

También: **`DELETE` no reinicia el `bigserial`**, así que `max(id)` dejó de servir como
conteo tras el primer reset. El conteo se hace con `returnAll` + `rows.length`.

</details>

---

## Estado actual

- ✅ n8n dedicado en `127.0.0.1:5681`, aislado (contenedor, volumen y puerto propios).
- ✅ Tabla `documents` con 92 filas limpias. Sin duplicados: se hizo reset antes de la
  corrida buena.
- ✅ **Los cuatro pipelines medidos con 8 métricas** en `docs/RESULTS.md`. Comparación
  cerrada.
- ✅ `sql/001`, `002` y `003` aplicados en Supabase por el usuario.
- ✅ Harness de evaluación en `eval/`, con venv y credencial propias.
- ✅ **`benchmark_extended_v2`: 100 preguntas construido y validado** (`build_v2.py` +
  `validate_dataset.py`). Q1-Q10 idénticas a v1 por construcción; Q11-Q100 nuevas.
  **Corrida interrumpida** el 2026-08-02 (ver fix del harness abajo): naive 100/100,
  hybrid 100/100, rerank_llm 100/100, rerank_cohere 74/100 — falta Q75-Q100 del
  pipeline cohere. Retomable con `--resume`.
- ✅ Presupuesto OpenAI: **~US$0,21 gastados de US$5** (incluye las corridas de prueba
  del fix, ~US$0,02).

## Nota de seguridad — credencial del harness de evaluación

`eval/` usa una `OPENAI_API_KEY` **distinta** de la que vive en la credencial de n8n, para
poder revocar el juez sin tocar el pipeline. Vive solo en `.env` (gitignoreado).

**Esta máquina ya tenía una `OPENAI_API_KEY` de usuario, de otro proyecto.** Sin
protección, el harness la habría tomado del entorno y facturado esa key en silencio,
produciendo resultados idénticos y creyendo que la separación de credenciales funcionaba.
Por eso `run_eval.ps1` **sobrescribe** la variable con el valor de `.env` y marca
`RAG_ENGINE_EVAL_KEY_SOURCE=dotenv`, y `ragas_eval.py` se niega a correr sin esa marca.
Invocar el script directamente aborta con un mensaje que explica por qué.

## Nota de seguridad — `N8N_BLOCK_ENV_ACCESS_IN_NODE=false`

Esta instancia permite que los nodos lean `$env`. Se activó porque el nodo Supabase de
n8n no expone RPC: la búsqueda híbrida va por HTTP Request y la URL del proyecto tiene
que llegar de algún lado, así que llega como `SUPABASE_URL` en el entorno del contenedor.

**El costo:** cualquier expresión de cualquier workflow puede leer **todo** el bloque
`environment` del contenedor, `N8N_ENCRYPTION_KEY` incluida. Con esa clave y una copia
del volumen se descifra cada credencial guardada.

Es aceptable **aquí y solo aquí**: instancia local, dedicada, de un solo usuario, sin
acceso de terceros y en loopback. **No es patrón para una instancia de cliente**, ni para
ninguna instancia donde otra persona pueda crear o editar workflows. Si esto llegara a
un entorno compartido, la alternativa es escribir la URL literal en el nodo o ponerla en
una credencial de tipo Header Auth, y dejar la variable bloqueada.

## Siguiente paso

**Retomar la corrida del benchmark extendido donde quedó.** La ejecución del
2026-08-02 murió en rerank_cohere Q75 (ver fix abajo). Los resultados ya persisten en
`evaluation/reports/20260802T142452__benchmark_extended_v2__e21536f/`; el comando para
completarla es:

```
python -m evaluation.runners.pipelines --resume 20260802T142452__benchmark_extended_v2__e21536f --dataset benchmark_extended_v2
```

Solo se ejecutan los pares faltantes (rerank_cohere Q75-Q100): ~6 min y ~US$0,06, contra
~28 min de una corrida completa. Después: scoring y `docs/RESULTS.md`.

## Fix del harness — runner congelado en rerank_cohere Q75 (2026-08-02)

**Síntoma:** la corrida de `benchmark_extended_v2` avanzó hasta rerank_cohere Q74 y
quedó >20 min sin escribir nada. El run quedó sin `manifest.json` y `--resume` no podía
retomarlo.

**Diagnóstico (evidencia, no suposición):** n8n registró la ejecución de Q75 como
**exitosa** 11 s después del último write de `runs.json`, y **nunca existió una
segunda ejecución** — es decir, el runner no estaba esperando la red (un timeout de 180 s
habría reintentado y n8n habría creado otra ejecución). El único punto bloqueante entre
la respuesta recibida y la persistencia era el `print()` síncrono: con stdout en un pipe
sin lector activo (consola/IDE), el buffer de 64 KB se llena y `print()` bloquea el hilo
principal para siempre. La consola se había congelado hacia rerank_llm Q77 (~100 KB de
salida acumulada) mientras el proceso siguió vivo y ejecutó cohere Q1-Q75 en silencio.

**Cambio (solo `evaluation/runners/pipelines.py`; nada de pipelines, prompts ni
dataset):**

1. **Consola en un worker thread** (cola + daemon): el stdout ya no puede congelar el
   run. Persistir escribe **antes** de imprimir, así un terminal atascado nunca pierde
   un resultado pagado.
2. **Persistencia atómica**: `runs.json` se escribe vía `.tmp` + `os.replace`; un fallo
   de escritura avisa y no mata la corrida.
3. **`--resume` robusto**: reconstruye el `manifest.json` faltante desde el nombre del
   directorio y `runs.json` (marca `resumed: true`), valida que `--dataset` coincida
   con el del run, conserva los pares ya completos (no re-ejecuta) y respeta el throttle
   al retomar.
4. **Excepciones más anchas**: `OSError`/`TimeoutError`/`HTTPError`/`JSONDecodeError`
   reintentan; cualquier otra falla se registra como `FAILED` y la corrida continúa en
   lugar de morir con traceback.
5. **Timeout 180 s → 90 s** y mensaje por intento de reintento (un webhook muerto se
   declara en ~5 min y con ruido visible, no en silencio).

**Validación:** corrida de 5 preguntas × 4 pipelines completada con manifest (Q4 cohere
tardó 72 s por lentitud real de n8n y sobrevivió); resume sin `manifest.json` probado
(Q6 preservado sin re-llamada, Q7 agregado, manifest reconstruido con provenance);
guard de dataset probado. Los directorios de prueba se eliminaron; `e21536f` quedó
intacto (mtime 14:56:43, 2,07 MB). Costo de las pruebas: ~US$0,02.

Candidatos posteriores, por si se retoma, en orden de valor:

1. **Un juez más fuerte.** Es la mayor debilidad del harness: `gpt-4o-mini` califica su
   propia salida. Repetir la evaluación con un juez de otra familia cambiaría la confianza
   en faithfulness más que cualquier mejora al retrieval.
2. **Un caso de prueba mejor que el glosario de la Q2.** Ningún reranker lo hundió, y
   probablemente porque el chunk *sí* es parcialmente relevante. Hace falta un pasaje
   léxicamente cercano y factualmente inútil para que la prueba discrimine. (El v2 ya
   aporta casos afines: `adversarial_retrieval` con 15 preguntas y `negative` con 10.)
3. **Los otros dos PDFs del corpus** (`NIST.SP.1299.pdf`, `_10-K-2025-As-Filed.pdf`), que
   siguen sin procesar. El 10-K en particular pondría a prueba el chunking contra tablas
   financieras, muy distinto de prosa normativa.

La vara está fijada: el reranker tiene que hundir el chunk de glosario del puesto 3 en la
Q2 y devolver los dos chunks de GOVERN al top 5 en la Q1.
