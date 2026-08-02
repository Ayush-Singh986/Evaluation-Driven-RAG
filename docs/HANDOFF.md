# Handoff — rag-engine

> Current state between sessions. Overwritten each block: reflects NOW, not history.

---

## Last block closed

**Bloque 2 — Búsqueda híbrida (vector + full-text, RRF)** — 2026-08-02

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
- ✅ Baseline naive e híbrido medidos y comparados en `docs/RESULTS.md`.
- ✅ `sql/001`, `002` y `003` aplicados en Supabase por el usuario.
- ✅ Presupuesto OpenAI prácticamente intacto (~US$0,002 de US$5).
- ⏳ Sin reranking todavía.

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

**PARO 2 — elección del reranker**, antes del Bloque 3. Hay que decidir entre un
cross-encoder alojado (Cohere Rerank, Jina) y un rerank por LLM con `gpt-4o-mini`, con su
trade-off de costo, latencia y dependencia externa. El agente se detiene aquí por diseño.

La vara está fijada: el reranker tiene que hundir el chunk de glosario del puesto 3 en la
Q2 y devolver los dos chunks de GOVERN al top 5 en la Q1.
