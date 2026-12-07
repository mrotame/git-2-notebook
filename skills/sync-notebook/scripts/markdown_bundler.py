import math
import re
from pathlib import Path
from typing import TypedDict

DEFAULT_MAX_WORDS = 300_000
DEFAULT_MIN_WORDS = 20_000
DEFAULT_MAX_BYTES = 50 * 1024 * 1024  # 50 MB

# Tupla interna: (rel_path, markdown_section, word_count, byte_size)
FileSection = tuple[str, str, int, int]


class BundledSource(TypedDict):
    title: str
    content: str
    word_count: int
    byte_size: int
    files: list[str]
    part_index: int
    total_parts: int


EXTENSION_TO_LANGUAGE: dict[str, str] = {
    ".py": "python",
    ".js": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".jsx": "jsx",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".md": "markdown",
    ".json": "json",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
    ".xml": "xml",
    ".html": "html",
    ".css": "css",
    ".scss": "scss",
    ".sql": "sql",
    ".sh": "bash",
    ".bash": "bash",
    ".zsh": "zsh",
    ".ps1": "powershell",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".cs": "csharp",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".rb": "ruby",
    ".php": "php",
    ".swift": "swift",
    ".dart": "dart",
    ".ini": "ini",
    ".cfg": "ini",
    ".env": "dotenv",
}

FILENAME_TO_LANGUAGE: dict[str, str] = {
    "dockerfile": "dockerfile",
    "makefile": "makefile",
}

_WORD_RE = re.compile(r"\w+")
_BACKTICK_RUN_RE = re.compile(r"`+")


def count_words(text: str) -> int:
    """Contagem conservadora de palavras/identificadores para código e texto."""
    return len(_WORD_RE.findall(text))


def count_bytes(text: str) -> int:
    """Retorna o tamanho em bytes UTF-8 do texto."""
    return len(text.encode("utf-8"))


def detect_language(rel_path: str) -> str:
    """Detecta a linguagem para syntax highlighting a partir do nome ou extensão."""
    path = Path(rel_path)
    by_name = FILENAME_TO_LANGUAGE.get(path.name.lower())
    if by_name:
        return by_name
    return EXTENSION_TO_LANGUAGE.get(path.suffix.lower(), "")


def choose_code_fence(text: str) -> str:
    """Escolhe uma cerca de crases maior que qualquer sequência interna no arquivo."""
    runs = _BACKTICK_RUN_RE.findall(text)
    longest = max((len(run) for run in runs), default=0)
    return "`" * max(3, longest + 1)


def format_file_section(
    rel_path: str,
    lines: list[str],
    part_label: str | None = None,
) -> str:
    """Formata um arquivo (ou parte dele) como seção Markdown com bloco de código."""
    body = "\n".join(lines)
    fence = choose_code_fence(body)
    lang = detect_language(rel_path)
    heading = f"## `{rel_path}` ({part_label})" if part_label else f"## `{rel_path}`"
    return f"{heading}\n\n{fence}{lang}\n{body}\n{fence}"


def _split_long_line(line: str, max_words: int, max_bytes: int) -> list[str]:
    """Quebra uma única linha gigante (ex.: arquivo minificado) em pedaços menores."""
    tokens = line.split(" ")
    pieces: list[str] = []
    current_tokens: list[str] = []

    def _flush() -> None:
        if current_tokens:
            pieces.append(" ".join(current_tokens))
            current_tokens.clear()

    for token in tokens:
        # Se um único token sem espaços já estoura os limites, fatia por caracteres
        if count_words(token) > max_words or count_bytes(token) > max_bytes:
            _flush()
            start = 0
            while start < len(token):
                step = max(1, min(len(token) - start, max_bytes))
                sub = token[start : start + step]
                while len(sub) > 1 and (
                    count_words(sub) > max_words or count_bytes(sub) > max_bytes
                ):
                    sub = sub[: max(1, len(sub) // 2)]
                pieces.append(sub)
                start += len(sub)
            continue

        candidate = " ".join(current_tokens + [token]) if current_tokens else token
        if current_tokens and (
            count_words(candidate) > max_words or count_bytes(candidate) > max_bytes
        ):
            _flush()
            current_tokens.append(token)
        else:
            current_tokens.append(token)

    _flush()
    return pieces or [""]


def split_oversized_file(
    rel_path: str,
    lines: list[str],
    max_words: int,
    max_bytes: int,
) -> list[FileSection]:
    """Fatia um único arquivo gigante em partes numeradas preservando o caminho."""
    # Reserva pequena para cabeçalho e cercas do bloco Markdown
    overhead_words = count_words(rel_path) + 8
    overhead_bytes = count_bytes(rel_path) + 64
    line_budget_words = max(1, max_words - overhead_words)
    line_budget_bytes = max(32, max_bytes - overhead_bytes)

    safe_lines: list[str] = []
    for line in lines:
        if count_words(line) <= line_budget_words and count_bytes(line) <= line_budget_bytes:
            safe_lines.append(line)
        else:
            safe_lines.extend(_split_long_line(line, line_budget_words, line_budget_bytes))

    chunks: list[list[str]] = []
    current_chunk: list[str] = []
    cur_words = 0
    cur_bytes = 0

    for line in safe_lines:
        l_words = count_words(line)
        l_bytes = count_bytes(line) + 1  # +1 para '\n'
        if current_chunk and (
            cur_words + l_words > line_budget_words
            or cur_bytes + l_bytes > line_budget_bytes
        ):
            chunks.append(current_chunk)
            current_chunk = [line]
            cur_words = l_words
            cur_bytes = l_bytes
        else:
            current_chunk.append(line)
            cur_words += l_words
            cur_bytes += l_bytes

    if current_chunk:
        chunks.append(current_chunk)

    total_chunks = len(chunks)
    sections: list[FileSection] = []
    for idx, chunk_lines in enumerate(chunks, start=1):
        md = format_file_section(rel_path, chunk_lines, part_label=f"parte {idx}/{total_chunks}")
        sections.append((rel_path, md, count_words(md), count_bytes(md)))
    return sections


def merge_small_tail(
    batches: list[list[FileSection]],
    min_words: int,
    max_words: int,
    max_bytes: int,
) -> list[list[FileSection]]:
    """Absorve o último lote no anterior caso fique abaixo de min_words e caiba no limite."""
    if len(batches) < 2:
        return batches

    last_words = sum(item[2] for item in batches[-1])
    last_bytes = sum(item[3] for item in batches[-1])
    if last_words >= min_words:
        return batches

    prev_words = sum(item[2] for item in batches[-2])
    prev_bytes = sum(item[3] for item in batches[-2])

    if prev_words + last_words <= max_words and prev_bytes + last_bytes <= max_bytes:
        merged = list(batches[:-2])
        merged.append(batches[-2] + batches[-1])
        return merged

    return batches


def build_repository_tree(file_paths: list[str]) -> str:
    """Gera a listagem estruturada de todos os arquivos do repositório."""
    return "\n".join(f"- `{path}`" for path in file_paths)


def _render_source(
    repo_name: str,
    batch: list[FileSection],
    part_index: int,
    total_parts: int,
    all_file_paths: list[str],
) -> BundledSource:
    """Monta o documento Markdown final em memória para uma fonte do Gemini Notebook."""
    unique_files = list(dict.fromkeys(item[0] for item in batch))
    header_lines = [
        f"# {repo_name} (Parte {part_index}/{total_parts})",
        "",
        "## Arquivos nesta fonte",
        *[f"- `{path}`" for path in unique_files],
    ]

    if part_index == 1:
        header_lines.extend(
            [
                "",
                "## Estrutura do repositório",
                build_repository_tree(all_file_paths),
            ]
        )

    body = "\n\n".join(item[1] for item in batch)
    content = "\n".join(header_lines) + "\n\n" + body + "\n"

    return {
        "title": f"{repo_name}-part-{part_index:02d}.md",
        "content": content,
        "word_count": count_words(content),
        "byte_size": count_bytes(content),
        "files": unique_files,
        "part_index": part_index,
        "total_parts": total_parts,
    }


def bundle_repository(
    repo_name: str,
    text_files: dict[str, list[str]],
    max_words: int = DEFAULT_MAX_WORDS,
    min_words: int = DEFAULT_MIN_WORDS,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> list[BundledSource]:
    """Processa o dicionário de `text_files` em memória e retorna a lista mínima
    e balanceada de fontes Markdown prontas para o Gemini Notebook.
    """
    if not text_files:
        return []

    sorted_paths = sorted(text_files.keys())
    sections: list[FileSection] = []

    for rel_path in sorted_paths:
        lines = text_files[rel_path]
        md = format_file_section(rel_path, lines)
        w_count = count_words(md)
        b_size = count_bytes(md)

        if w_count > max_words or b_size > max_bytes:
            sections.extend(split_oversized_file(rel_path, lines, max_words, max_bytes))
        else:
            sections.append((rel_path, md, w_count, b_size))

    total_words = sum(item[2] for item in sections)
    total_bytes = sum(item[3] for item in sections)

    if total_words <= max_words and total_bytes <= max_bytes:
        batches = [sections]
    else:
        estimated_parts = max(
            math.ceil(total_words / max_words),
            math.ceil(total_bytes / max_bytes),
            1,
        )
        target_words = min(max_words, math.ceil(total_words / estimated_parts))
        target_bytes = min(max_bytes, math.ceil(total_bytes / estimated_parts))

        batches: list[list[FileSection]] = []
        current_batch: list[FileSection] = []
        cur_words = 0
        cur_bytes = 0

        for item in sections:
            item_words = item[2]
            item_bytes = item[3]

            exceeds_hard_limit = (
                cur_words + item_words > max_words
                or cur_bytes + item_bytes > max_bytes
            )
            reached_balanced_target = (
                len(batches) + 1 < estimated_parts
                and (cur_words >= target_words or cur_bytes >= target_bytes)
            )

            if current_batch and (exceeds_hard_limit or reached_balanced_target):
                batches.append(current_batch)
                current_batch = [item]
                cur_words = item_words
                cur_bytes = item_bytes
            else:
                current_batch.append(item)
                cur_words += item_words
                cur_bytes += item_bytes

        if current_batch:
            batches.append(current_batch)

        batches = merge_small_tail(batches, min_words, max_words, max_bytes)

    total_parts = len(batches)
    return [
        _render_source(repo_name, batch, idx, total_parts, sorted_paths)
        for idx, batch in enumerate(batches, start=1)
    ]