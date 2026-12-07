---
name: sync-notebook
description: Empacota o repositório atual em memória (ignorando pastas de ambiente, segredos, lockfiles e .gitignore) e sincroniza o conteúdo com o Gemini Notebook via CLI nlm.
---

# Sync Notebook

Use esta skill quando o usuário pedir para sincronizar, enviar ou atualizar o repositório atual no Gemini Notebook.

## Regras de parâmetros

1. **Diretório do projeto:** passe sempre `--repo-dir "."` (referente à raiz do workspace aberto).
2. **Nome do Notebook:**
   - Se o usuário informar explicitamente um nome de notebook no pedido, passe `--notebook "<nome>"`. O script salvará automaticamente essa configuração em `AGENTS.md` (ou `CLAUDE.md`, se já existir) no formato `NotebookLM: <nome>`.
   - Se o usuário **não** informar um nome, não passe `--notebook` — o script lerá o nome salvo em `AGENTS.md`/`CLAUDE.md` ou usará o nome da pasta do repositório como padrão.
3. **Arquivos nativos (binários suportados pelo Gemini Notebook):**
   - Documentos (`.pdf`, `.docx`, `.pptx`, `.epub`) são incluídos automaticamente.
   - Passe `--include-images` **apenas** se o usuário pedir explicitamente para enviar imagens.
   - Passe `--include-audio` **apenas** se o usuário pedir explicitamente para enviar áudios.
4. **Autenticação (`--auto-login`):**
   - **Não** passe `--auto-login` na primeira execução.
   - Use `--auto-login` apenas depois que o script retornar `"status": "auth_required"` e o usuário confirmar que deseja abrir o navegador para fazer login.

## Execução

Localize `scripts/sync.py` relativo ao diretório desta skill e execute com Python 3:

```bash
python3 "<caminho-da-skill>/scripts/sync.py" --repo-dir "."