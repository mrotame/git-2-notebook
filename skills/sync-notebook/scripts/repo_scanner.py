import os
import subprocess
from pathlib import Path
from typing import Literal, TypedDict

NativeCategory = Literal["documents", "images", "audio"]


class NativeFiles(TypedDict):
    documents: list[str]
    images: list[str]
    audio: list[str]


class ScanResult(TypedDict):
    text_files: dict[str, list[str]]
    native_files: NativeFiles


# Pastas de ambiente, dependências, cache, build e IDEs de múltiplas linguagens
IGNORED_DIRS: set[str] = {
    # Controle de versão
    ".git",
    ".svn",
    ".hg",
    # Python
    "venv",
    ".venv",
    "env",
    ".env",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".eggs",
    "htmlcov",
    "site-packages",
    # JavaScript / TypeScript / Web
    "node_modules",
    ".next",
    ".nuxt",
    ".svelte-kit",
    ".turbo",
    ".parcel-cache",
    ".cache",
    "bower_components",
    # Build / saída genérica
    "dist",
    "build",
    "out",
    "coverage",
    # Java / Kotlin / JVM
    "target",
    ".gradle",
    ".mvn",
    # .NET / C# / C++
    "bin",
    "obj",
    "packages",
    "cmake-build-debug",
    "cmake-build-release",
    # Go / PHP / Ruby / Dart / Elixir
    "vendor",
    ".bundle",
    ".dart_tool",
    "_build",
    "deps",
    # Infra / Cloud
    ".terraform",
    ".serverless",
    # IDEs e SO
    ".idea",
    ".vscode",
    ".vs",
}

IGNORED_DIR_SUFFIXES: tuple[str, ...] = (".egg-info",)

# Arquivos de segredos e credenciais (nunca coletados nem lidos)
IGNORED_SECRET_FILES: set[str] = {
    ".env",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "id_rsa",
    "id_dsa",
    "id_ecdsa",
    "id_ed25519",
}

ALLOWED_ENV_EXAMPLES: set[str] = {
    ".env.example",
    ".env.sample",
    ".env.template",
}

IGNORED_SECRET_EXTENSIONS: set[str] = {
    ".pem",
    ".key",
    ".p12",
    ".pfx",
    ".jks",
    ".keystore",
}

# Lockfiles gerados automaticamente (alto volume, baixo valor arquitetural)
IGNORED_LOCKFILES: set[str] = {
    "package-lock.json",
    "yarn.lock",
    "pnpm-lock.yaml",
    "bun.lock",
    "bun.lockb",
    "poetry.lock",
    "uv.lock",
    "pipfile.lock",
    "cargo.lock",
    "composer.lock",
    "gemfile.lock",
    "go.sum",
    "pubspec.lock",
    "podfile.lock",
    "flake.lock",
    "packages.lock.json",
    "mix.lock",
}

# Formatos binários aceitos nativamente pelo Gemini Notebook (upload direto)
NOTEBOOK_NATIVE_EXTENSIONS: dict[NativeCategory, set[str]] = {
    "documents": {".pdf", ".docx", ".pptx", ".epub"},
    "images": {
        ".avif", ".bmp", ".gif", ".heic", ".heif", ".ico",
        ".jp2", ".jpe", ".jpeg", ".jpg", ".png", ".tif", ".tiff", ".webp",
    },
    "audio": {
        ".3g2", ".3gp", ".aac", ".aif", ".aifc", ".aiff", ".amr", ".au",
        ".avi", ".cda", ".m4a", ".mid", ".mp3", ".mp4", ".mpeg", ".ogg",
        ".opus", ".ra", ".ram", ".snd", ".wav", ".wma",
    },
}

# Formatos binários NÃO suportados diretamente pelo Gemini Notebook
IGNORED_UNSUPPORTED_EXTENSIONS: set[str] = {
    # Compactados
    ".zip", ".tar", ".gz", ".bz2", ".xz", ".7z", ".rar",
    # Office legado e Excel (não aceitos diretamente)
    ".doc", ".ppt", ".xls", ".xlsx",
    # Vídeo/áudio sem suporte direto
    ".mov", ".mkv", ".flac",
    # Executáveis, libs e bytecode
    ".exe", ".dll", ".so", ".dylib", ".class", ".jar", ".war", ".pyc", ".pyo",
    # Fontes
    ".woff", ".woff2", ".ttf", ".eot", ".otf",
    # Bancos de dados binários
    ".sqlite", ".sqlite3", ".db",
}


def should_ignore_dir(dir_name: str) -> bool:
    """Retorna True se o diretório deve ser ignorado na varredura."""
    if dir_name in IGNORED_DIRS:
        return True
    return dir_name.endswith(IGNORED_DIR_SUFFIXES)


def should_ignore_file(file_path: Path) -> bool:
    """Retorna True se o arquivo for segredo, credencial ou lockfile."""
    name_lower = file_path.name.lower()
    ext_lower = file_path.suffix.lower()

    if name_lower in IGNORED_SECRET_FILES:
        return True

    if name_lower.startswith(".env.") and name_lower not in ALLOWED_ENV_EXAMPLES:
        return True

    if ext_lower in IGNORED_SECRET_EXTENSIONS:
        return True

    if name_lower in IGNORED_LOCKFILES:
        return True

    return False


def get_git_ignored_paths(root: Path, rel_paths: list[str]) -> set[str]:
    """Consulta `git check-ignore` em lote para identificar caminhos ignorados pelo .gitignore.
    Retorna conjunto vazio se a pasta não for um repositório Git ou se o git não estiver disponível.
    """
    if not rel_paths:
        return set()

    try:
        proc = subprocess.run(
            ["git", "check-ignore", "--stdin", "-z"],
            cwd=root,
            input="\0".join(rel_paths),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except (FileNotFoundError, OSError):
        return set()

    # returncode 0 = alguns arquivos ignorados; 1 = nenhum ignorado; 128 = fora de repo git
    if proc.returncode != 0:
        return set()

    return {entry for entry in proc.stdout.split("\0") if entry}


def classify_native_file(file_path: Path) -> NativeCategory | None:
    """Retorna a categoria nativa do Gemini Notebook se a extensão for suportada."""
    ext = file_path.suffix.lower()
    for category, extensions in NOTEBOOK_NATIVE_EXTENSIONS.items():
        if ext in extensions:
            return category
    return None


def is_binary_file(file_path: Path) -> bool:
    """Detecta arquivos binários não suportados pela extensão ou presença de byte nulo."""
    if file_path.suffix.lower() in IGNORED_UNSUPPORTED_EXTENSIONS:
        return True

    try:
        with file_path.open("rb") as f:
            chunk = f.read(8192)
        return b"\x00" in chunk
    except OSError:
        return True


def read_file_lines(file_path: Path) -> list[str] | None:
    """Lê um arquivo de texto UTF-8 e retorna a lista de linhas sem quebras finais."""
    if is_binary_file(file_path):
        return None

    try:
        content = file_path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return None

    return content.splitlines()


def scan_repository(
    base_dir: Path | str | None = None,
    respect_gitignore: bool = True,
) -> ScanResult:
    """Percorre recursivamente a pasta informada (ou o diretório atual) e separa
    arquivos de texto (lidos linha a linha) e arquivos binários suportados
    nativamente pelo Gemini Notebook, ignorando pastas de ambiente, segredos,
    lockfiles e entradas do .gitignore.
    """
    root = Path(base_dir).resolve() if base_dir is not None else Path(os.getcwd()).resolve()
    candidates: list[tuple[str, Path]] = []

    for current_root, dirs, files in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not should_ignore_dir(d))

        for filename in sorted(files):
            file_path = Path(current_root) / filename
            if file_path.is_symlink():
                continue

            if should_ignore_file(file_path):
                continue

            rel_path = file_path.relative_to(root).as_posix()
            candidates.append((rel_path, file_path))

    git_ignored: set[str] = set()
    if respect_gitignore and candidates:
        git_ignored = get_git_ignored_paths(root, [rel for rel, _ in candidates])

    text_files: dict[str, list[str]] = {}
    native_files: NativeFiles = {
        "documents": [],
        "images": [],
        "audio": [],
    }

    for rel_path, file_path in candidates:
        if rel_path in git_ignored:
            continue

        native_category = classify_native_file(file_path)
        if native_category is not None:
            native_files[native_category].append(rel_path)
            continue

        lines = read_file_lines(file_path)
        if lines is None:
            continue

        text_files[rel_path] = lines

    return {
        "text_files": dict(sorted(text_files.items())),
        "native_files": {
            "documents": sorted(native_files["documents"]),
            "images": sorted(native_files["images"]),
            "audio": sorted(native_files["audio"]),
        },
    }