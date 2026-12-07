import sys
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "skills" / "sync-notebook" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import markdown_bundler  # noqa: E402


def _make_words(prefix: str, count: int) -> list[str]:
    """Gera linhas contendo exatamente `count` palavras."""
    words_per_line = 10
    lines: list[str] = []
    remaining = count
    idx = 0
    while remaining > 0:
        take = min(words_per_line, remaining)
        lines.append(" ".join(f"{prefix}{idx + i}" for i in range(take)))
        idx += take
        remaining -= take
    return lines


class TestMarkdownBundler(unittest.TestCase):
    def test_empty_repository_returns_empty_list(self):
        result = markdown_bundler.bundle_repository("meu-repo", {})
        self.assertEqual(result, [])

    def test_small_repository_produces_single_source_with_tree_and_code_blocks(self):
        text_files = {
            "README.md": ["# Meu Projeto", "Descricao simples"],
            "src/app.py": ["def main():", "    return 42"],
        }

        sources = markdown_bundler.bundle_repository("meu-repo", text_files)

        self.assertEqual(len(sources), 1)
        src = sources[0]
        self.assertEqual(src["title"], "meu-repo-part-01.md")
        self.assertEqual(src["part_index"], 1)
        self.assertEqual(src["total_parts"], 1)
        self.assertEqual(src["files"], ["README.md", "src/app.py"])
        self.assertIn("# meu-repo (Parte 1/1)", src["content"])
        self.assertIn("## Estrutura do repositório", src["content"])
        self.assertIn("```python", src["content"])
        self.assertIn("return 42", src["content"])
        self.assertGreater(src["word_count"], 0)
        self.assertGreater(src["byte_size"], 0)

    def test_uses_longer_code_fence_when_file_contains_triple_backticks(self):
        text_files = {
            "docs/guia.md": ["Exemplo:", "```python", "print(1)", "```"],
        }

        sources = markdown_bundler.bundle_repository("meu-repo", text_files)
        content = sources[0]["content"]

        self.assertIn("````markdown", content)
        self.assertIn("````\n", content + "\n")

    def test_splits_large_repository_into_balanced_sources(self):
        # 4 arquivos de ~85 palavras cada (~340 palavras no total)
        # Com max_words=300, deve dividir de forma balanceada em 2 partes (2 + 2), não 3 + 1
        text_files = {
            "a.py": _make_words("wa", 80),
            "b.py": _make_words("wb", 80),
            "c.py": _make_words("wc", 80),
            "d.py": _make_words("wd", 80),
        }

        sources = markdown_bundler.bundle_repository(
            "meu-repo",
            text_files,
            max_words=300,
            min_words=20,
        )

        self.assertEqual(len(sources), 2)
        self.assertEqual(sources[0]["title"], "meu-repo-part-01.md")
        self.assertEqual(sources[1]["title"], "meu-repo-part-02.md")
        self.assertEqual(sources[0]["files"], ["a.py", "b.py"])
        self.assertEqual(sources[1]["files"], ["c.py", "d.py"])
        # Árvore global só aparece na primeira parte
        self.assertIn("## Estrutura do repositório", sources[0]["content"])
        self.assertNotIn("## Estrutura do repositório", sources[1]["content"])

    def test_merge_small_tail_absorbs_orphan_when_it_fits_in_previous_batch(self):
        batch_1 = [("a.py", "texto a", 150, 1000)]
        batch_2 = [("b.py", "texto b", 10, 100)]

        merged = markdown_bundler.merge_small_tail(
            [batch_1, batch_2],
            min_words=30,
            max_words=200,
            max_bytes=5000,
        )

        self.assertEqual(len(merged), 1)
        self.assertEqual([item[0] for item in merged[0]], ["a.py", "b.py"])

    def test_splits_single_oversized_file_by_lines_preserving_path(self):
        # 1 único arquivo com 250 palavras e limite de 100 palavras
        text_files = {
            "db/dump.sql": _make_words("col", 250),
        }

        sources = markdown_bundler.bundle_repository(
            "meu-repo",
            text_files,
            max_words=100,
            min_words=10,
        )

        self.assertGreaterEqual(len(sources), 3)
        self.assertIn("## `db/dump.sql` (parte 1/", sources[0]["content"])
        self.assertIn("## `db/dump.sql` (parte 2/", sources[1]["content"])
        for src in sources:
            self.assertEqual(src["files"], ["db/dump.sql"])

    def test_splits_single_minified_giant_line(self):
        giant_line = " ".join(f"tok{i}" for i in range(180))
        text_files = {"dist_copy/minified.json": [giant_line]}

        sources = markdown_bundler.bundle_repository(
            "meu-repo",
            text_files,
            max_words=60,
            min_words=5,
        )

        self.assertGreaterEqual(len(sources), 3)
        full_output = "\n".join(src["content"] for src in sources)
        self.assertIn("tok0", full_output)
        self.assertIn("tok179", full_output)

    def test_splits_when_byte_limit_is_exceeded(self):
        # Poucas palavras, mas linhas longas em bytes
        text_files = {
            "a.txt": ["a" * 300],
            "b.txt": ["b" * 300],
            "c.txt": ["c" * 300],
        }

        sources = markdown_bundler.bundle_repository(
            "meu-repo",
            text_files,
            max_words=100_000,
            min_words=1,
            max_bytes=500,
        )

        self.assertGreaterEqual(len(sources), 2)
        all_files = [f for src in sources for f in src["files"]]
        self.assertEqual(all_files, ["a.txt", "b.txt", "c.txt"])


if __name__ == "__main__":
    unittest.main()