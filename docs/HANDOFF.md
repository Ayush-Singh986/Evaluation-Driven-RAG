# Handoff — rag-engine

> Current state between sessions. Overwritten each block: reflects NOW, not history.

---

## Last block closed

**Bloque 1b — Ingesta de NIST CSF 2.0** — 2026-08-02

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

---

## Estado actual

- ✅ n8n dedicado en `127.0.0.1:5681`, aislado (contenedor, volumen y puerto propios).
- ✅ Tabla `documents` con 92 filas limpias. Sin duplicados: se hizo reset antes de la
  corrida buena.
- ✅ Presupuesto OpenAI prácticamente intacto (~US$0,0006 de US$5).
- ⏳ Sin flujo de consulta todavía.

## Siguiente paso

**Bloque 1c — baseline naive**: pregunta → embedding → similitud vectorial pura
(`match_documents`) → `gpt-4o-mini` → respuesta, con 2 preguntas reales sobre el CSF.
