import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, TypedDict

from markdown_bundler import BundledSource

MANAGED_PREFIX = "[repo-sync]"
_UNSAFE_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*]+')


class SyncResult(TypedDict):
    ok: bool
    notebook_id: str | None
    notebook_name: str
    notebook_created: bool
    deleted_sources: list[str]
    uploaded_markdown: list[str]
    uploaded_native: list[str]
    errors: list[str]


def _sanitize_filename(name: str) -> str:
    """Remove caracteres inválidos para nomes de arquivo em Windows/Linux/macOS."""
    return _UNSAFE_FILENAME_CHARS_RE.sub("_", name).strip()


def managed_repo_prefix(repo_name: str) -> str:
    """Retorna o prefixo usado para identificar fontes gerenciadas deste repositório."""
    return f"{MANAGED_PREFIX} {_sanitize_filename(repo_name)}-"


def build_managed_markdown_title(bundle_title: str) -> str:
    """Gera o nome de arquivo/fonte gerenciado para um bundle Markdown."""
    return f"{MANAGED_PREFIX} {_sanitize_filename(bundle_title)}"


def build_managed_native_title(repo_name: str, rel_path: str) -> str:
    """Gera o nome de arquivo/fonte gerenciado para um arquivo nativo preservando a extensão."""
    flattened = rel_path.replace("\\", "/").replace("/", "__")
    return f"{managed_repo_prefix(repo_name)}{_sanitize_filename(flattened)}"


def is_managed_source(source_title: str, repo_name: str) -> bool:
    """Retorna True se o título da fonte pertence ao conjunto gerenciado deste repositório."""
    return source_title.strip().startswith(managed_repo_prefix(repo_name))


def _run_nlm(nlm_path: str, args: list[str]) -> tuple[bool, str]:
    """Executa um subcomando do CLI `nlm` capturando stdout/stderr."""
    try:
        proc = subprocess.run(
            [nlm_path, *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError as exc:
        return False, str(exc)

    if proc.returncode == 0:
        return True, (proc.stdout or proc.stderr).strip()

    error_output = (proc.stderr or proc.stdout).strip()
    return False, error_output


def _parse_json_list(raw_output: str, fallback_keys: tuple[str, ...]) -> list[dict[str, Any]] | None:
    """Extrai uma lista de objetos de uma saída JSON (lista direta ou envelopada em dict)."""
    try:
        parsed = json.loads(raw_output)
    except json.JSONDecodeError:
        return None

    if isinstance(parsed, list):
        return [item for item in parsed if isinstance(item, dict)]

    if isinstance(parsed, dict):
        for key in fallback_keys:
            value = parsed.get(key)
            if isinstance(value, list):
                return [item for item in value if isinstance(item, dict)]

    return None


def _extract_id(item: dict[str, Any]) -> str | None:
    for key in ("id", "notebook_id", "source_id"):
        val = item.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return None


def _extract_title(item: dict[str, Any]) -> str:
    for key in ("title", "name"):
        val = item.get(key)
        if isinstance(val, str):
            return val.strip()
    return ""


def list_notebooks(nlm_path: str) -> tuple[list[dict[str, Any]] | None, str | None]:
    """Lista todos os notebooks disponíveis na conta autenticada."""
    ok, output = _run_nlm(nlm_path, ["notebook", "list", "--json"])
    if not ok:
        return None, f"Falha ao listar notebooks: {output}"

    items = _parse_json_list(output, fallback_keys=("notebooks", "items", "data"))
    if items is None:
        return None, f"Resposta inesperada ao listar notebooks: {output}"

    return items, None


def get_or_create_notebook(
    nlm_path: str,
    notebook_name: str,
) -> tuple[str | None, bool, str | None]:
    """Localiza o notebook pelo nome (case-insensitive) ou cria um novo se não existir.
    Retorna (notebook_id, created, error_message).
    """
    notebooks, err = list_notebooks(nlm_path)
    if err is not None or notebooks is None:
        return None, False, err

    target_lower = notebook_name.strip().lower()
    for nb in notebooks:
        if _extract_title(nb).lower() == target_lower:
            nb_id = _extract_id(nb)
            if nb_id:
                return nb_id, False, None

    ok, output = _run_nlm(nlm_path, ["notebook", "create", notebook_name, "--json"])
    if not ok:
        return None, False, f"Falha ao criar notebook '{notebook_name}': {output}"

    try:
        created_data = json.loads(output)
        if isinstance(created_data, dict):
            nb_id = _extract_id(created_data)
            if nb_id:
                return nb_id, True, None
    except json.JSONDecodeError:
        pass

    # Fallback: relista caso o comando `create` não retorne o ID em JSON
    notebooks_after, err_after = list_notebooks(nlm_path)
    if err_after is not None or notebooks_after is None:
        return None, True, err_after

    for nb in notebooks_after:
        if _extract_title(nb).lower() == target_lower:
            nb_id = _extract_id(nb)
            if nb_id:
                return nb_id, True, None

    return None, True, f"Notebook '{notebook_name}' foi criado, mas seu ID não foi localizado."


def delete_managed_sources(
    nlm_path: str,
    notebook_id: str,
    repo_name: str,
) -> tuple[list[str], list[str]]:
    """Remove do notebook apenas as fontes antigas com o prefixo gerenciado deste repositório."""
    ok, output = _run_nlm(nlm_path, ["source", "list", notebook_id, "--json"])
    if not ok:
        return [], [f"Falha ao listar fontes do notebook: {output}"]

    sources = _parse_json_list(output, fallback_keys=("sources", "items", "data"))
    if sources is None:
        return [], [f"Resposta inesperada ao listar fontes: {output}"]

    deleted: list[str] = []
    errors: list[str] = []

    for src in sources:
        title = _extract_title(src)
        if not is_managed_source(title, repo_name):
            continue

        src_id = _extract_id(src)
        if not src_id:
            continue

        del_ok, del_output = _run_nlm(nlm_path, ["source", "delete", src_id, "--confirm"])
        if del_ok:
            deleted.append(title)
        else:
            errors.append(f"Falha ao remover fonte '{title}' ({src_id}): {del_output}")

    return deleted, errors


def upload_file_source(nlm_path: str, notebook_id: str, file_path: Path) -> tuple[bool, str]:
    """Envia um arquivo para o Gemini Notebook e aguarda a indexação (`--wait`)."""
    return _run_nlm(
        nlm_path,
        ["source", "add", notebook_id, "--file", str(file_path), "--wait"],
    )


def sync_to_notebook(
    nlm_path: str,
    notebook_name: str,
    repo_name: str,
    repo_path: Path,
    bundled_sources: list[BundledSource],
    native_file_paths: list[str],
) -> SyncResult:
    """Orquestra a sincronização completa no Gemini Notebook:
    1. Encontra ou cria o notebook pelo nome.
    2. Remove apenas fontes antigas com o prefixo `[repo-sync] <repo_name>-`.
    3. Envia os Markdowns empacotados e os arquivos nativos usando um diretório
       temporário efêmero (limpo automaticamente ao terminar).
    """
    notebook_id, created, nb_err = get_or_create_notebook(nlm_path, notebook_name)
    if nb_err or not notebook_id:
        return {
            "ok": False,
            "notebook_id": None,
            "notebook_name": notebook_name,
            "notebook_created": created,
            "deleted_sources": [],
            "uploaded_markdown": [],
            "uploaded_native": [],
            "errors": [nb_err or "Erro desconhecido ao resolver notebook."],
        }

    deleted_sources, errors = delete_managed_sources(nlm_path, notebook_id, repo_name)
    uploaded_markdown: list[str] = []
    uploaded_native: list[str] = []

    with tempfile.TemporaryDirectory(prefix="repo-notebook-sync-") as tmp_dir:
        tmp_root = Path(tmp_dir)

        for bundle in bundled_sources:
            managed_name = build_managed_markdown_title(bundle["title"])
            temp_md = tmp_root / managed_name
            temp_md.write_text(bundle["content"], encoding="utf-8")

            ok, output = upload_file_source(nlm_path, notebook_id, temp_md)
            if ok:
                uploaded_markdown.append(managed_name)
            else:
                errors.append(f"Falha ao enviar '{managed_name}': {output}")

        for rel_path in native_file_paths:
            original_file = repo_path / rel_path
            if not original_file.is_file():
                errors.append(f"Arquivo nativo não encontrado: {rel_path}")
                continue

            managed_name = build_managed_native_title(repo_name, rel_path)
            temp_native = tmp_root / managed_name
            shutil.copy2(original_file, temp_native)

            ok, output = upload_file_source(nlm_path, notebook_id, temp_native)
            if ok:
                uploaded_native.append(managed_name)
            else:
                errors.append(f"Falha ao enviar '{managed_name}': {output}")

    return {
        "ok": len(errors) == 0,
        "notebook_id": notebook_id,
        "notebook_name": notebook_name,
        "notebook_created": created,
        "deleted_sources": deleted_sources,
        "uploaded_markdown": uploaded_markdown,
        "uploaded_native": uploaded_native,
        "errors": errors,
    }