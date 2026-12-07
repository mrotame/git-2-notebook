# Repo Notebook Sync

Plugin para **Antigravity** e ferramenta de linha de comando em Python que empacota repositórios inteiros em memória e sincroniza o código-fonte e documentos com o **Gemini Notebook** via [`gemini-notebook-mcp-cli`](https://github.com/jacob-bd/gemini-notebook-mcp-cli).

Projetado para fluxos de pesquisa arquitetural, geração de planos de implementação e desenvolvimento assistido por agentes sem poluir o repositório com arquivos temporários.

---

## Principais recursos

- **Empacotamento inteligente em memória:** concatena arquivos de texto em Markdown estruturado com árvore do repositório no topo e detecção automática de linguagem nos blocos de código (ajustando cercas de crases dinamicamente).
- **Divisão balanceada sem perda de contexto:** respeita limites conservadores por fonte (**300.000 palavras** e **50 MB**), evitando tanto fontes gigantes quanto fragmentação excessiva. Arquivos individuais só são fatiados caso ultrapassem sozinhos o limite.
- **Filtros de segurança integrados:** ignora automaticamente pastas de ambiente/dependências/build (`venv`, `.venv`, `node_modules`, `.git`, `dist`, `build`, `target`, `vendor`, etc.), arquivos de segredos (`.env`, `*.pem`, `*.key`, `id_rsa` — preservando `.env.example`), lockfiles (`package-lock.json`, `uv.lock`, `Cargo.lock`, etc.) e regras do `.gitignore`.
- **Suporte a arquivos nativos do Gemini Notebook:** envia automaticamente documentos suportados (`.pdf`, `.docx`, `.pptx`, `.epub`). Imagens e áudios ficam desativados por padrão para economizar slots de fontes e podem ser habilitados sob demanda.
- **Resync seguro:** todas as fontes enviadas recebem o prefixo `[repo-sync] <nome-do-repo>-`. Ao sincronizar novamente, apenas as fontes antigas daquele repositório são removidas — suas pesquisas manuais, artigos e outros repositórios no mesmo caderno permanecem intactos.
- **Zero dependências Python externas:** os scripts usam apenas a biblioteca padrão do Python 3.10+ e instalam o CLI `nlm` automaticamente (`uv` → `pipx` → `pip`) caso não esteja presente.
- **Zero lixo em disco:** os arquivos enviados são gravados em um diretório temporário efêmero e apagados automaticamente ao fim da execução.

---

## Pré-requisitos

- **Python 3.10+**
- **Git** (usado para instalar o `nlm` e respeitar o `.gitignore` do projeto)
- **Antigravity** *(opcional, caso queira usar como plugin/skill)*

---

## Instalação

### Como plugin no Antigravity

Diretamente do GitHub:

```bash
agy plugin install [https://github.com/](https://github.com/)<seu-usuario>/<seu-repositorio>
```

Ou a partir de um clone local:

```bash
git clone [https://github.com/](https://github.com/)<seu-usuario>/<seu-repositorio>.git
cd <seu-repositorio>
agy plugin install .
```

### Uso direto via CLI (sem Antigravity)

Basta clonar o repositório e executar `skills/sync-notebook/scripts/main.py` com Python 3 a partir da raiz do projeto que deseja sincronizar.

---

## Uso

### 1. Via Antigravity (Skill)

Abra qualquer projeto no Antigravity e peça:

> Sincronizar este repositório com o Gemini Notebook

Para direcionar a um notebook específico (e salvar a escolha no projeto):

> Sincronizar este repositório no notebook "Arquitetura Backend"

Para incluir imagens ou áudios suportados:

> Sincronizar este repositório com o Gemini Notebook incluindo imagens

### 2. Via terminal (CLI)

Execute na raiz do projeto que deseja sincronizar:

```bash
python3 /caminho/para/skills/sync-notebook/scripts/main.py
```

#### Opções disponíveis

| Flag | Descrição | Padrão |
| :--- | :--- | :--- |
| `--repo-dir <caminho>` | Diretório do repositório a sincronizar | Diretório atual (`os.getcwd()`) |
| `--notebook <nome>` | Nome do Gemini Notebook (salvo automaticamente em `AGENTS.md` ou `CLAUDE.md`) | Config salva ou nome da pasta |
| `--include-images` | Inclui imagens suportadas (`.png`, `.jpg`, `.webp`, etc.) | Desativado |
| `--include-audio` | Inclui áudios suportados (`.mp3`, `.wav`, `.m4a`, etc.) | Desativado |
| `--no-gitignore` | Desativa a filtragem via `.gitignore` | `.gitignore` ativo |
| `--auto-login` | Abre o navegador automaticamente via `nlm login` se não houver sessão ativa | Desativado |

A saída é sempre um **JSON estruturado** no `stdout` com o status da operação, resumo de arquivos/palavras e detalhes das fontes removidas e enviadas.

---

## Resolução do nome do Notebook

O script define qual Gemini Notebook usar seguindo esta ordem de prioridade:

1. **Parâmetro `--notebook "<nome>"`:** usa o nome informado e grava `NotebookLM: <nome>` em `AGENTS.md` (se existir), senão em `CLAUDE.md` (se existir), ou cria `AGENTS.md`.
2. **Arquivo de configuração existente:** lê a linha `NotebookLM: <nome>` em `AGENTS.md` ou `CLAUDE.md`.
3. **Nome da pasta do repositório:** fallback automático caso nenhum nome tenha sido configurado.

Se não existir um notebook com o nome resolvido na sua conta, o script cria um novo automaticamente.

---

## Autenticação

O plugin compartilha as mesmas credenciais locais do servidor MCP `gemini-notebook-mcp-cli` (salvas em `~/.notebooklm-mcp-cli/profiles/`).

- Se você já usa o MCP autenticado na máquina, nenhum login adicional é necessário.
- Caso não exista sessão ativa (ou os cookies tenham expirado), o script retorna `"status": "auth_required"` antes de varrer o repositório.
- Para autenticar uma única vez no terminal:

```bash
nlm login --storage protected
```

Ou execute o script com `--auto-login` para abrir o navegador e continuar o sync automaticamente após o login.

---

## Estrutura do projeto

```text
.
├── plugin.json
├── README.md
├── .gitignore
├── skills/
│   └── sync-notebook/
│       ├── SKILL.md
│       └── scripts/
│           ├── main.py              # Orquestrador principal e CLI
│           ├── nlm_installer.py     # Verifica/instala o gemini-notebook-mcp-cli
│           ├── nlm_auth.py          # Verifica sessão e gerencia login
│           ├── repo_scanner.py      # Varre o repo filtrando segredos, lockfiles e .gitignore
│           ├── markdown_bundler.py  # Empacota texto em fontes Markdown balanceadas
│           └── nlm_sync.py          # Cria/busca notebook, limpa prefixo e envia fontes
└── tests/
    ├── test_nlm_installer.py
    ├── test_nlm_auth.py
    ├── test_repo_scanner.py
    ├── test_markdown_bundler.py
    └── test_nlm_sync.py
```

---

## Testes

O projeto utiliza apenas o módulo nativo `unittest` do Python. Para rodar toda a suíte:

```bash
python3 -m unittest discover -s tests -v
```