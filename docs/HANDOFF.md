# Handoff — rag-engine

> Current state between sessions. Overwritten each block: reflects NOW, not history.

---

## Last block closed

**Bloque 1a — Scaffold + instancia n8n dedicada** — 2026-08-01

- Repo inicializado en `C:\rag-engine` (rama `master`), `.gitignore` cubriendo `.env`,
  `.venv/`, artefactos de evaluación y estado de n8n.
- `N8N_ENCRYPTION_KEY` generada (24 bytes aleatorios) y guardada en `.env`, que está
  gitignoreado. Sin esa clave las credenciales almacenadas quedan ilegibles.
- Instancia n8n dedicada arriba.

### Evidencia

```
docker ps --filter name=rag-n8n
rag-n8n   Up   127.0.0.1:5681->5678/tcp
curl 127.0.0.1:5681  ->  HTTP 200
```

`netstat` muestra **solo** `127.0.0.1:5681`; no hay binding en `0.0.0.0`.

**Puerto 5681, no 5680.** 5680 ya está ocupado por otro contenedor n8n de esta máquina
(`0.0.0.0:5680->5678/tcp`).

### Corpus

Los nombres reales difieren del brief:

| Brief          | Archivo real              | Tamaño |
| -------------- | ------------------------- | ------ |
| nist-csf.pdf   | `NIST.CSWP.29.pdf`        | 1,5 MB |
| nist-guide.pdf | `NIST.SP.1299.pdf`        | 2,2 MB |
| apple-10k.pdf  | `_10-K-2025-As-Filed.pdf` | 1,8 MB |

`NIST.CSWP.29.pdf` es el más chico → es el único que se procesa (control de costo).

---

## Estado actual

- ✅ n8n dedicado corriendo, aislado de los otros proyectos.
- ⏳ **Bloqueado en PARO OBLIGADO 1**: el agente no tiene acceso a Supabase.
  Falta que el usuario ejecute `sql/001_documents_and_match.sql` y cree las dos
  credenciales en n8n (Supabase + OpenAI).
- ⏳ Sin ingesta, sin embeddings, sin gasto de OpenAI todavía. Presupuesto intacto.

## Siguiente paso

1. Usuario: correr `sql/001_documents_and_match.sql` en el editor SQL de Supabase.
2. Usuario: crear en n8n (`http://127.0.0.1:5681`) las credenciales **Supabase API**
   (Project URL + `service_role` key) y **OpenAI API**.
3. Agente: Bloque 1b — workflow de ingesta de `NIST.CSWP.29.pdf`
   (chunking 1000/150 → `text-embedding-3-small` → Supabase).
