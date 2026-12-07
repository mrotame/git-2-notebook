import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_GIT_URL = "git+https://github.com/jacob-bd/gemini-notebook-mcp-cli.git"


def find_nlm_executable() -> str | None:
    """Procura o executável 'nlm' no PATH e em diretórios comuns de ferramentas."""
    found = shutil.which("nlm")
    if found:
        return found

    home = Path.home()
    exe_name = "nlm.exe" if os.name == "nt" else "nlm"
    candidate_paths = [
        home / ".local" / "bin" / exe_name,
        home / ".cargo" / "bin" / exe_name,
        Path(sys.executable).parent / exe_name,
    ]

    for path in candidate_paths:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)

    return None


def get_install_strategies() -> list[tuple[str, list[str]]]:
    """Monta a lista de instaladores disponíveis em ordem de preferência."""
    strategies: list[tuple[str, list[str]]] = []

    if shutil.which("uv"):
        strategies.append(("uv", ["uv", "tool", "install", REPO_GIT_URL]))

    if shutil.which("pipx"):
        strategies.append(("pipx", ["pipx", "install", REPO_GIT_URL]))

    strategies.append(
        ("pip", [sys.executable, "-m", "pip", "install", "--user", REPO_GIT_URL])
    )
    return strategies


def _run_install_command(cmd: list[str]) -> tuple[bool, str]:
    """Executa um comando de instalação e captura stdout/stderr."""
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode == 0:
            return True, proc.stdout.strip()
        error_output = (proc.stderr or proc.stdout).strip()
        return False, error_output
    except Exception as exc:
        return False, str(exc)


def ensure_nlm_installed() -> dict:
    """Garante que o CLI 'nlm' (gemini-notebook-mcp-cli) esteja instalado."""
    existing = find_nlm_executable()
    if existing:
        return {
            "ok": True,
            "already_installed": True,
            "method": "existing",
            "nlm_path": existing,
            "message": "CLI 'nlm' já está instalado.",
        }

    errors: list[str] = []

    for method, cmd in get_install_strategies():
        success, output = _run_install_command(cmd)
        if success:
            nlm_path = find_nlm_executable()
            if nlm_path:
                return {
                    "ok": True,
                    "already_installed": False,
                    "method": method,
                    "nlm_path": nlm_path,
                    "message": f"CLI 'nlm' instalado com sucesso via {method}.",
                }
            errors.append(
                f"{method}: comando finalizou sem erro, mas o executável 'nlm' não foi encontrado no PATH."
            )
        else:
            errors.append(f"{method}: {output}")

    return {
        "ok": False,
        "already_installed": False,
        "method": None,
        "nlm_path": None,
        "message": "Falha ao instalar o gemini-notebook-mcp-cli automaticamente.",
        "errors": errors,
    }