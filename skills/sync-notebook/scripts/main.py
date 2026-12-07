import argparse
import json
import os
import re
import sys
from pathlib import Path

from markdown_bundler import bundle_repository
from nlm_auth import ensure_authenticated
from nlm_installer import ensure_nlm_installed
from nlm_sync import sync_to_notebook
from repo_scanner import scan_repository

NOTEBOOK_CONFIG_FILES = ("AGENTS.md", "CLAUDE.md")
_NOTEBOOK_LINE_RE = re.compile(r"^\s*NotebookLM\s*:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)


def read_saved_notebook_name(repo_path: Path) -> tuple[str | None, str | None]:
    """Procura `NotebookLM: <nome>` em AGENTS.md ou CLAUDE.md.
    Retorna (nome_encontrado, nome_do_arquivo) ou (None, None).
    """
    for filename in NOTEBOOK_CONFIG_FILES:
        config_path = repo_path / filename
        if not config_path.is_file():
            continue
        try:
            content = config_path.read_text(encoding="utf-8")
        except OSError:
            continue

        match = _NOTEBOOK_LINE_RE.search(content)
        if match:
            value = match.group(1).strip()
            if value:
                return value, filename

    return None, None


def save_notebook_name(repo_path: Path, notebook_name: str) -> str:
    """Salva `NotebookLM: <nome>` em AGENTS.md (se existir), senão em CLAUDE.md
    (se existir), ou cria AGENTS.md caso nenhum dos dois exista.
    Retorna o nome do arquivo atualizado.
    """
    target_filename = NOTEBOOK_CONFIG_FILES[0]
    for filename in NOTEBOOK_CONFIG_FILES:
        if (repo_path / filename).is_file():
            target_filename = filename
            break

    target_path = repo_path / target_filename
    new_line = f"NotebookLM: {notebook_name}"

    if target_path.is_file():
        content = target_path.read_text(encoding="utf-8")
        if _NOTEBOOK_LINE_RE.search(content):
            updated = _NOTEBOOK_LINE_RE.sub(new_line, content, count=1)
        else:
            separator = "" if (not content or content.endswith("\n")) else "\n"
            updated = f"{content}{separator}{new_line}\n"
        target_path.write_text(updated, encoding="utf-8")
    else:
        target_path.write_text(f"{new_line}\n", encoding="utf-8")

    return target_filename


def resolve_notebook_name(
    repo_path: Path,
    repo_name: str,
    cli_notebook: str | None,
) -> dict:
    """Resolve o nome do notebook seguindo a ordem:
    1. --notebook passado via CLI/Skill (e salva em AGENTS.md ou CLAUDE.md)
    2. Valor já salvo em AGENTS.md ou CLAUDE.md
    3. Nome da pasta do repositório
    """
    if cli_notebook and cli_notebook.strip():
        cleaned = cli_notebook.strip()
        saved_file = save_notebook_name(repo_path, cleaned)
        return {
            "name": cleaned,
            "source": "cli",
            "saved_to": saved_file,
        }

    saved_name, saved_file = read_saved_notebook_name(repo_path)
    if saved_name:
        return {
            "name": saved_name,
            "source": saved_file,
            "saved_to": None,
        }

    return {
        "name": repo_name,
        "source": "repo_name",
        "saved_to": None,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Empacota o repositório atual e sincroniza com o Gemini Notebook."
    )
    parser.add_argument(
        "--repo-dir",
        default=os.getcwd(),
        help="Caminho do repositório atual (padrão: diretório de trabalho atual).",
    )
    parser.add_argument(
        "--notebook",
        default=None,
        help="Nome do Gemini Notebook a utilizar (será salvo em AGENTS.md ou CLAUDE.md).",
    )
    parser.add_argument(
        "--include-images",
        action="store_true",
        help="Inclui arquivos de imagem suportados no envio.",
    )
    parser.add_argument(
        "--include-audio",
        action="store_true",
        help="Inclui arquivos de áudio suportados no envio.",
    )
    parser.add_argument(
        "--no-gitignore",
        action="store_true",
        help="Ignora as regras do .gitignore durante a varredura.",
    )
    parser.add_argument(
        "--auto-login",
        action="store_true",
        help="Abre o navegador automaticamente para login via `nlm login` se não houver sessão ativa.",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    repo_path = Path(args.repo_dir).resolve()

    if not repo_path.is_dir():
        print(
            json.dumps(
                {
                    "status": "error",
                    "step": "validate_repo",
                    "message": f"Diretório não encontrado: {repo_path}",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        sys.exit(1)

    repo_name = repo_path.name

    # Sessão 1: Garantir que o CLI do gemini-notebook-mcp-cli está instalado
    install_status = ensure_nlm_installed()
    if not install_status["ok"]:
        print(
            json.dumps(
                {
                    "status": "error",
                    "step": "install_nlm",
                    "details": install_status,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        sys.exit(1)

    # Sessão 2: Verificar autenticação no Gemini Notebook antes de varrer o repositório
    auth_status = ensure_authenticated(
        install_status["nlm_path"],
        auto_login=args.auto_login,
    )
    if not auth_status["ok"]:
        is_pending_auth = auth_status["auth_required"] and not args.auto_login
        print(
            json.dumps(
                {
                    "status": "auth_required" if is_pending_auth else "error",
                    "step": "check_auth",
                    "command": auth_status["command"],
                    "message": auth_status["message"],
                    "details": auth_status,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        sys.exit(0 if is_pending_auth else 1)

    # Resolver (e persistir, se informado) o nome do Gemini Notebook
    notebook_info = resolve_notebook_name(repo_path, repo_name, args.notebook)

    # Sessão 3: Varrer o repositório
    scan_result = scan_repository(
        base_dir=repo_path,
        respect_gitignore=not args.no_gitignore,
    )

    # Sessão 4: Empacotar arquivos de texto em memória
    bundled_sources = bundle_repository(repo_name, scan_result["text_files"])

    # Selecionar arquivos nativos conforme a política padrão
    native_files = scan_result["native_files"]
    selected_native = {
        "documents": native_files["documents"],
        "images": native_files["images"] if args.include_images else [],
        "audio": native_files["audio"] if args.include_audio else [],
    }
    selected_native_paths = (
        selected_native["documents"]
        + selected_native["images"]
        + selected_native["audio"]
    )

    # Sessão 5: Sincronizar no Gemini Notebook via CLI `nlm`
    sync_result = sync_to_notebook(
        nlm_path=install_status["nlm_path"],
        notebook_name=notebook_info["name"],
        repo_name=repo_name,
        repo_path=repo_path,
        bundled_sources=bundled_sources,
        native_file_paths=selected_native_paths,
    )

    resultado = {
        "status": "ok" if sync_result["ok"] else "error",
        "step": "sync_notebook",
        "repo_name": repo_name,
        "repo_path": str(repo_path),
        "notebook": notebook_info,
        "nlm": install_status,
        "auth": auth_status,
        "sync": sync_result,
        "summary": {
            "text_files_count": len(scan_result["text_files"]),
            "markdown_sources_count": len(bundled_sources),
            "total_words": sum(src["word_count"] for src in bundled_sources),
            "markdown_sources": [
                {
                    "title": src["title"],
                    "word_count": src["word_count"],
                    "byte_size": src["byte_size"],
                    "files_count": len(src["files"]),
                }
                for src in bundled_sources
            ],
            "native_files_selected": {
                "documents": len(selected_native["documents"]),
                "images": len(selected_native["images"]),
                "audio": len(selected_native["audio"]),
            },
            "native_files_skipped": {
                "images": 0 if args.include_images else len(native_files["images"]),
                "audio": 0 if args.include_audio else len(native_files["audio"]),
            },
        },
    }

    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    if not sync_result["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()