import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "skills" / "sync-notebook" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import nlm_sync  # noqa: E402
from markdown_bundler import BundledSource  # noqa: E402


class TestNlmSync(unittest.TestCase):
    # --- 1. Identificação de fontes gerenciadas ---

    def test_is_managed_source_matches_only_current_repo(self):
        self.assertTrue(
            nlm_sync.is_managed_source("[repo-sync] meu-repo-part-01.md", "meu-repo")
        )
        self.assertTrue(
            nlm_sync.is_managed_source("[repo-sync] meu-repo-docs__guia.pdf", "meu-repo")
        )
        self.assertFalse(
            nlm_sync.is_managed_source("[repo-sync] outro-repo-part-01.md", "meu-repo")
        )
        self.assertFalse(
            nlm_sync.is_managed_source("Artigo de Pesquisa.pdf", "meu-repo")
        )

    # --- 2. Busca e criação de notebook ---

    @patch("nlm_sync._run_nlm")
    def test_get_or_create_notebook_finds_existing_case_insensitive(self, mock_run):
        notebooks_json = json.dumps(
            [
                {"id": "nb-1", "title": "Outro Projeto"},
                {"id": "nb-2", "title": "Meu-Repo"},
            ]
        )
        mock_run.return_value = (True, notebooks_json)

        nb_id, created, err = nlm_sync.get_or_create_notebook("/bin/nlm", "meu-repo")

        self.assertEqual(nb_id, "nb-2")
        self.assertFalse(created)
        self.assertIsNone(err)
        mock_run.assert_called_once_with("/bin/nlm", ["notebook", "list", "--json"])

    @patch("nlm_sync._run_nlm")
    def test_get_or_create_notebook_creates_when_missing(self, mock_run):
        mock_run.side_effect = [
            (True, "[]"),
            (True, json.dumps({"id": "nb-novo", "title": "meu-repo"})),
        ]

        nb_id, created, err = nlm_sync.get_or_create_notebook("/bin/nlm", "meu-repo")

        self.assertEqual(nb_id, "nb-novo")
        self.assertTrue(created)
        self.assertIsNone(err)
        self.assertEqual(mock_run.call_count, 2)
        self.assertEqual(
            mock_run.call_args_list[1].args,
            ("/bin/nlm", ["notebook", "create", "meu-repo", "--json"]),
        )

    @patch("nlm_sync._run_nlm")
    def test_get_or_create_notebook_falls_back_to_relist_if_create_not_json(self, mock_run):
        mock_run.side_effect = [
            (True, "[]"),
            (True, "Notebook 'meu-repo' created successfully"),
            (True, json.dumps([{"id": "nb-99", "title": "meu-repo"}])),
        ]

        nb_id, created, err = nlm_sync.get_or_create_notebook("/bin/nlm", "meu-repo")

        self.assertEqual(nb_id, "nb-99")
        self.assertTrue(created)
        self.assertIsNone(err)
        self.assertEqual(mock_run.call_count, 3)

    # --- 3. Remoção seletiva de fontes antigas ---

    @patch("nlm_sync._run_nlm")
    def test_delete_managed_sources_preserves_manual_sources(self, mock_run):
        sources_json = json.dumps(
            [
                {"id": "src-1", "title": "[repo-sync] meu-repo-part-01.md"},
                {"id": "src-2", "title": "Documentacao Externa.pdf"},
                {"id": "src-3", "title": "[repo-sync] meu-repo-docs__spec.pdf"},
                {"id": "src-4", "title": "[repo-sync] outro-repo-part-01.md"},
            ]
        )
        mock_run.side_effect = [
            (True, sources_json),  # source list
            (True, "deleted"),     # delete src-1
            (True, "deleted"),     # delete src-3
        ]

        deleted, errors = nlm_sync.delete_managed_sources("/bin/nlm", "nb-1", "meu-repo")

        self.assertEqual(
            deleted,
            ["[repo-sync] meu-repo-part-01.md", "[repo-sync] meu-repo-docs__spec.pdf"],
        )
        self.assertEqual(errors, [])
        self.assertEqual(mock_run.call_count, 3)
        self.assertEqual(
            mock_run.call_args_list[1].args,
            ("/bin/nlm", ["source", "delete", "src-1", "--confirm"]),
        )
        self.assertEqual(
            mock_run.call_args_list[2].args,
            ("/bin/nlm", ["source", "delete", "src-3", "--confirm"]),
        )

    # --- 4. Fluxo completo (upload em dir efêmero sem deixar lixo) ---

    def test_sync_to_notebook_full_flow_uploads_and_cleans_temp_files(self):
        with tempfile.TemporaryDirectory() as tmp_repo:
            repo_path = Path(tmp_repo)
            pdf_path = repo_path / "docs" / "arquitetura.pdf"
            pdf_path.parent.mkdir(parents=True, exist_ok=True)
            pdf_path.write_bytes(b"%PDF-1.7\x00conteudo")

            bundled: list[BundledSource] = [
                {
                    "title": "meu-repo-part-01.md",
                    "content": "# meu-repo (Parte 1/1)\n\nconteudo",
                    "word_count": 5,
                    "byte_size": 32,
                    "files": ["app.py"],
                    "part_index": 1,
                    "total_parts": 1,
                }
            ]

            uploaded_paths: list[Path] = []

            def fake_run_nlm(_nlm_path: str, args: list[str]) -> tuple[bool, str]:
                if args == ["notebook", "list", "--json"]:
                    return True, json.dumps([{"id": "nb-42", "title": "meu-repo"}])
                if args == ["source", "list", "nb-42", "--json"]:
                    return True, json.dumps(
                        [
                            {"id": "old-1", "title": "[repo-sync] meu-repo-part-01.md"},
                            {"id": "keep-1", "title": "Pesquisa Manual"},
                        ]
                    )
                if args == ["source", "delete", "old-1", "--confirm"]:
                    return True, "deleted"
                if args[:3] == ["source", "add", "nb-42"] and "--file" in args:
                    file_arg = Path(args[args.index("--file") + 1])
                    # Durante o upload o arquivo efêmero deve existir em disco
                    self.assertTrue(file_arg.is_file())
                    uploaded_paths.append(file_arg)
                    return True, "added"
                return False, f"Comando inesperado: {args}"

            with patch("nlm_sync._run_nlm", side_effect=fake_run_nlm):
                result = nlm_sync.sync_to_notebook(
                    nlm_path="/bin/nlm",
                    notebook_name="meu-repo",
                    repo_name="meu-repo",
                    repo_path=repo_path,
                    bundled_sources=bundled,
                    native_file_paths=["docs/arquitetura.pdf"],
                )

            self.assertTrue(result["ok"])
            self.assertEqual(result["notebook_id"], "nb-42")
            self.assertFalse(result["notebook_created"])
            self.assertEqual(result["deleted_sources"], ["[repo-sync] meu-repo-part-01.md"])
            self.assertEqual(result["uploaded_markdown"], ["[repo-sync] meu-repo-part-01.md"])
            self.assertEqual(
                result["uploaded_native"],
                ["[repo-sync] meu-repo-docs__arquitetura.pdf"],
            )
            self.assertEqual(result["errors"], [])

            # Após o término, nenhum arquivo temporário deve sobrar em disco
            self.assertEqual(len(uploaded_paths), 2)
            for temp_file in uploaded_paths:
                self.assertFalse(temp_file.exists())

    @patch("nlm_sync._run_nlm", return_value=(False, "CLI error: token expired"))
    def test_sync_to_notebook_returns_error_when_list_fails(self, _mock_run):
        with tempfile.TemporaryDirectory() as tmp_repo:
            result = nlm_sync.sync_to_notebook(
                nlm_path="/bin/nlm",
                notebook_name="meu-repo",
                repo_name="meu-repo",
                repo_path=Path(tmp_repo),
                bundled_sources=[],
                native_file_paths=[],
            )

        self.assertFalse(result["ok"])
        self.assertIsNone(result["notebook_id"])
        self.assertEqual(len(result["errors"]), 1)
        self.assertIn("token expired", result["errors"][0])


if __name__ == "__main__":
    unittest.main()