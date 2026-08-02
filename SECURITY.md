# Security

This project runs RAG pipelines against paid APIs (OpenAI, Cohere, Supabase). The keys
never belong in the repository: they live in `.env` (gitignored) and in n8n credentials
stored in the container volume.

## If you find a credential in the repository

Treat any API key, token or credential found in tracked files — or in git history — as
**compromised**:

1. **Revoke and rotate it** in the provider dashboard (OpenAI API keys, Cohere API
   keys, Supabase project keys). Do not reuse the same key elsewhere.
2. **Do not paste the key** in an issue, a comment or a PR description.
3. **Report it privately**: GitHub → *Security* tab → *Report a vulnerability*,
   describing where the credential is (file and commit) without the value.
4. If the leaked key is `N8N_ENCRYPTION_KEY`, rotate it, then recreate the n8n
   credentials from scratch — the encryption key wraps every stored credential.

## CI guard

The `checks` workflow runs a scan for secret-like tokens on every push and fails if one
is found in tracked files.
