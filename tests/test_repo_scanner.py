import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "skills" / "sync-notebook" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import repo_scanner  # noqa: E402


class TestRepoScanner(unittest.TestCase):
    def setUp(self):
        self._temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self._temp_dir.name)

    def tearDown(self):
        self._temp_dir.cleanup()

    def _create_file(self, relative_path: str, content: str | bytes) -> Path:
        file_path = self.root / relative_path
        file_path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            file_path.write_bytes(content)
        else:
            file_path.write_text(content, encoding="utf-8")
        return file_path

    def test_scans_text_files_recursively_and_returns_lines_dict(self):
        self._create_file("arquivo1.py", "line1\nline2\n")
        self._create_file("docs/arquivo2.md", "# Titulo\nparagrafo")

        result = repo_scanner.scan_repository(self.root)

        self.assertEqual(
            result["text_files"],
            {
                "arquivo1.py": ["line1", "line2"],
                "docs/arquivo2.md": ["# Titulo", "paragrafo"],
            },
        )
        self.assertEqual(
            result["native_files"],
            {"documents": [], "images": [], "audio": []},
        )

    def test_defaults_to_current_working_directory(self):
        self._create_file("app.py", "print('ok')\n")

        previous_cwd = os.getcwd()
        try:
            os.chdir(self.root)
            result = repo_scanner.scan_repository()
        finally:
            os.chdir(previous_cwd)

        self.assertEqual(result["text_files"], {"app.py": ["print('ok')"]})

    def test_ignores_environment_dependency_and_build_directories(self):
        self._create_file("src/main.py", "x = 1\n")

        ignored_paths = [
            "venv/lib/site.py",
            ".venv/bin/activate",
            "node_modules/pkg/index.js",
            ".git/config",
            "__pycache__/main.cpython-312.pyc",
            "dist/bundle.js",
            "build/output.txt",
            "target/debug/app.rs",
            "vendor/pkg/lib.go",
            ".gradle/cache.txt",
            "obj/Debug/temp.cs",
            "bin/Release/app.dll",
            ".next/server/page.js",
            ".pytest_cache/README.md",
            ".idea/workspace.xml",
            ".vscode/settings.json",
        ]
        for rel_path in ignored_paths:
            self._create_file(rel_path, "ignored content")

        result = repo_scanner.scan_repository(self.root)

        self.assertEqual(list(result["text_files"].keys()), ["src/main.py"])

    def test_ignores_secret_files_and_keeps_env_examples(self):
        self._create_file("src/config.py", "DEBUG = False\n")
        self._create_file(".env.example", "API_KEY=coloque_sua_chave\n")

        secret_paths = [
            ".env",
            ".env.local",
            ".env.production",
            "certs/server.pem",
            "certs/private.key",
            "keys/id_rsa",
            "keys/id_ed25519",
            "auth/cert.p12",
            "auth/store.jks",
            ".npmrc",
            ".pypirc",
        ]
        for rel_path in secret_paths:
            self._create_file(rel_path, "SUPER_SECRET_VALUE")

        result = repo_scanner.scan_repository(self.root)

        self.assertEqual(
            list(result["text_files"].keys()),
            [".env.example", "src/config.py"],
        )

    def test_ignores_lockfiles_across_ecosystems(self):
        self._create_file("package.json", '{"name": "app"}\n')
        self._create_file("pyproject.toml", '[project]\nname = "app"\n')

        lockfiles = [
            "package-lock.json",
            "yarn.lock",
            "pnpm-lock.yaml",
            "bun.lock",
            "poetry.lock",
            "uv.lock",
            "Pipfile.lock",
            "Cargo.lock",
            "composer.lock",
            "Gemfile.lock",
            "go.sum",
            "pubspec.lock",
            "Podfile.lock",
            "flake.lock",
            "packages.lock.json",
        ]
        for rel_path in lockfiles:
            self._create_file(rel_path, "lockfile content")

        result = repo_scanner.scan_repository(self.root)

        self.assertEqual(
            list(result["text_files"].keys()),
            ["package.json", "pyproject.toml"],
        )

    def test_ignored_files_are_never_read_from_disk(self):
        self._create_file(".env", "SECRET=123")
        self._create_file("package-lock.json", "{}")
        self._create_file("main.py", "print(1)")

        with patch(
            "repo_scanner.read_file_lines",
            wraps=repo_scanner.read_file_lines,
        ) as mock_read:
            result = repo_scanner.scan_repository(self.root)

        read_names = [call.args[0].name for call in mock_read.call_args_list]
        self.assertEqual(read_names, ["main.py"])
        self.assertEqual(list(result["text_files"].keys()), ["main.py"])

    def test_respects_gitignore_when_inside_git_repository(self):
        if not shutil.which("git"):
            self.skipTest("git não está instalado neste ambiente")

        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self._create_file(".gitignore", "*.log\nrelatorios/\nsegredo_custom.txt\n")
        self._create_file("src/app.py", "ok = True\n")
        self._create_file("debug.log", "linha de log\n")
        self._create_file("relatorios/anual.pdf", b"%PDF-1.7\x00binary")
        self._create_file("segredo_custom.txt", "nao coletar\n")

        result = repo_scanner.scan_repository(self.root)

        self.assertEqual(
            list(result["text_files"].keys()),
            [".gitignore", "src/app.py"],
        )
        self.assertEqual(result["native_files"]["documents"], [])

    @patch("repo_scanner.subprocess.run", side_effect=FileNotFoundError("git not found"))
    def test_graceful_fallback_when_git_is_unavailable(self, _mock_run):
        self._create_file("app.py", "x = 1\n")

        result = repo_scanner.scan_repository(self.root)

        self.assertEqual(result["text_files"], {"app.py": ["x = 1"]})

    def test_collects_notebook_supported_binary_files_by_category(self):
        self._create_file("readme.md", "ola mundo")
        self._create_file("docs/manual.pdf", b"%PDF-1.7\x00binary")
        self._create_file("docs/spec.DOCX", b"PK\x03\x04\x00binary")
        self._create_file("slides/deck.pptx", b"PK\x03\x04\x00binary")
        self._create_file("books/guia.epub", b"PK\x03\x04\x00binary")
        self._create_file("assets/diagrama.png", b"\x89PNG\r\n\x1a\n\x00\x00")
        self._create_file("assets/foto.webp", b"RIFF\x00\x00WEBP")
        self._create_file("audio/reuniao.mp3", b"ID3\x03\x00\x00")
        self._create_file("audio/nota.wav", b"RIFF\x00\x00WAVE")

        result = repo_scanner.scan_repository(self.root)

        self.assertEqual(result["text_files"], {"readme.md": ["ola mundo"]})
        self.assertEqual(
            result["native_files"]["documents"],
            ["books/guia.epub", "docs/manual.pdf", "docs/spec.DOCX", "slides/deck.pptx"],
        )
        self.assertEqual(
            result["native_files"]["images"],
            ["assets/diagrama.png", "assets/foto.webp"],
        )
        self.assertEqual(
            result["native_files"]["audio"],
            ["audio/nota.wav", "audio/reuniao.mp3"],
        )

    def test_ignores_unsupported_binary_files(self):
        self._create_file("readme.md", "ola mundo")
        self._create_file("planilha.xlsx", b"PK\x03\x04\x00binary")
        self._create_file("legado.doc", b"\xd0\xcf\x11\xe0\x00")
        self._create_file("arquivo.zip", b"PK\x03\x04\x00")
        self._create_file("programa.exe", b"MZ\x90\x00")
        self._create_file("dados.bin", b"\x00\xff\xfe\xfd")

        result = repo_scanner.scan_repository(self.root)

        self.assertEqual(result["text_files"], {"readme.md": ["ola mundo"]})
        self.assertEqual(
            result["native_files"],
            {"documents": [], "images": [], "audio": []},
        )

    def test_handles_empty_file(self):
        self._create_file("empty.txt", "")

        result = repo_scanner.scan_repository(self.root)

        self.assertEqual(result["text_files"], {"empty.txt": []})

    def test_returns_keys_sorted_alphabetically(self):
        self._create_file("z_last.py", "z")
        self._create_file("a_first.py", "a")
        self._create_file("m_dir/b_mid.py", "b")

        result = repo_scanner.scan_repository(self.root)

        self.assertEqual(
            list(result["text_files"].keys()),
            ["a_first.py", "m_dir/b_mid.py", "z_last.py"],
        )


if __name__ == "__main__":
    unittest.main()