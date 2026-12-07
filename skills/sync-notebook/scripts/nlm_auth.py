import subprocess
from typing import TypedDict

DEFAULT_STORAGE = "protected"


class AuthResult(TypedDict):
    ok: bool
    authenticated: bool
    auth_required: bool
    login_performed: bool
    command: str | None
    message: str
    details: str


def build_login_command(nlm_path: str, storage: str = DEFAULT_STORAGE) -> list[str]:
    """Monta a lista de argumentos para o comando de login sem prompts interativos de storage."""
    return [nlm_path, "login", "--storage", storage]


def format_user_login_command(storage: str = DEFAULT_STORAGE) -> str:
    """Retorna o comando legível para o usuário/agente executar quando o login for necessário."""
    return f"nlm login --storage {storage}"


def check_auth(nlm_path: str) -> tuple[bool, str]:
    """Verifica silenciosamente se há uma sessão válida do Gemini Notebook."""
    try:
        proc = subprocess.run(
            [nlm_path, "login", "--check"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        return False, str(exc)

    output = (proc.stdout or proc.stderr).strip()
    if proc.returncode == 0:
        return True, output

    error_output = (proc.stderr or proc.stdout).strip()
    return False, error_output


def run_interactive_login(
    nlm_path: str,
    storage: str = DEFAULT_STORAGE,
) -> tuple[bool, str]:
    """Dispara o login interativo abrindo o navegador via CLI `nlm`."""
    cmd = build_login_command(nlm_path, storage=storage)
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError as exc:
        return False, str(exc)

    if proc.returncode == 0:
        return True, (proc.stdout or proc.stderr).strip()

    error_output = (proc.stderr or proc.stdout).strip()
    return False, error_output


def ensure_authenticated(
    nlm_path: str,
    auto_login: bool = False,
    storage: str = DEFAULT_STORAGE,
) -> AuthResult:
    """Garante que o CLI `nlm` possui uma sessão ativa.

    - Se já estiver autenticado, retorna sucesso imediato.
    - Se não estiver e `auto_login=False`, retorna `auth_required=True` com o comando
      para o usuário/agente autorizar o login.
    - Se não estiver e `auto_login=True`, executa o login interativo e revalida a sessão.
    """
    is_valid, check_details = check_auth(nlm_path)
    if is_valid:
        return {
            "ok": True,
            "authenticated": True,
            "auth_required": False,
            "login_performed": False,
            "command": None,
            "message": "Sessão do Gemini Notebook ativa.",
            "details": check_details,
        }

    user_cmd = format_user_login_command(storage=storage)

    if not auto_login:
        return {
            "ok": False,
            "authenticated": False,
            "auth_required": True,
            "login_performed": False,
            "command": user_cmd,
            "message": "Nenhuma sessão ativa do Gemini Notebook encontrada. É necessário fazer login.",
            "details": check_details,
        }

    login_ok, login_details = run_interactive_login(nlm_path, storage=storage)
    if not login_ok:
        return {
            "ok": False,
            "authenticated": False,
            "auth_required": True,
            "login_performed": False,
            "command": user_cmd,
            "message": "Falha ao executar o login interativo do Gemini Notebook.",
            "details": login_details,
        }

    recheck_valid, recheck_details = check_auth(nlm_path)
    if not recheck_valid:
        return {
            "ok": False,
            "authenticated": False,
            "auth_required": True,
            "login_performed": True,
            "command": user_cmd,
            "message": "O comando de login terminou, mas a sessão ainda não está válida.",
            "details": recheck_details,
        }

    return {
        "ok": True,
        "authenticated": True,
        "auth_required": False,
        "login_performed": True,
        "command": None,
        "message": "Login realizado e sessão do Gemini Notebook validada com sucesso.",
        "details": recheck_details,
    }