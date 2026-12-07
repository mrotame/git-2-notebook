import sys
import unittest
from pathlib import Path
from unittest.mock import patch

# Adiciona a pasta scripts ao sys.path para importar o módulo diretamente
SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "skills" / "sync-notebook" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import nlm_installer  # noqa: E402


class TestNlmInstaller(unittest.TestCase):
    # --- 1. Descoberta do executável ---

    @patch("nlm_installer.shutil.which", return_value="/usr/local/bin/nlm")
    def test_find_nlm_in_path(self, _mock_which):
        self.assertEqual(nlm_installer.find_nlm_executable(), "/usr/local/bin/nlm")

    @patch("nlm_installer.os.access", return_value=True)
    @patch("nlm_installer.Path.is_file", return_value=True)
    @patch("nlm_installer.shutil.which", return_value=None)
    def test_find_nlm_in_candidate_directory(self, _mock_which, _mock_is_file, _mock_access):
        found = nlm_installer.find_nlm_executable()
        assert found is not None
        self.assertIn("nlm", found)

    @patch("nlm_installer.Path.is_file", return_value=False)
    @patch("nlm_installer.shutil.which", return_value=None)
    def test_find_nlm_returns_none_when_missing(self, _mock_which, _mock_is_file):
        self.assertIsNone(nlm_installer.find_nlm_executable())

    # --- 2. Ordem de estratégias ---

    @patch("nlm_installer.shutil.which", side_effect=lambda name: f"/bin/{name}")
    def test_strategies_priority_with_all_tools(self, _mock_which):
        methods = [name for name, _cmd in nlm_installer.get_install_strategies()]
        self.assertEqual(methods, ["uv", "pipx", "pip"])

    @patch("nlm_installer.shutil.which", return_value=None)
    def test_strategies_fallback_only_pip(self, _mock_which):
        methods = [name for name, _cmd in nlm_installer.get_install_strategies()]
        self.assertEqual(methods, ["pip"])

    # --- 3. Fluxo principal (ensure_nlm_installed) ---

    @patch("nlm_installer._run_install_command")
    @patch("nlm_installer.find_nlm_executable", return_value="/usr/local/bin/nlm")
    def test_already_installed_skips_installation(self, _mock_find, mock_run):
        result = nlm_installer.ensure_nlm_installed()

        self.assertTrue(result["ok"])
        self.assertTrue(result["already_installed"])
        self.assertEqual(result["method"], "existing")
        self.assertEqual(result["nlm_path"], "/usr/local/bin/nlm")
        mock_run.assert_not_called()

    @patch("nlm_installer._run_install_command", return_value=(True, "installed"))
    @patch("nlm_installer.get_install_strategies", return_value=[("uv", ["uv", "tool", "install"])])
    @patch("nlm_installer.find_nlm_executable", side_effect=[None, "/home/user/.local/bin/nlm"])
    def test_installs_successfully_on_first_strategy(self, _mock_find, _mock_strategies, mock_run):
        result = nlm_installer.ensure_nlm_installed()

        self.assertTrue(result["ok"])
        self.assertFalse(result["already_installed"])
        self.assertEqual(result["method"], "uv")
        self.assertEqual(result["nlm_path"], "/home/user/.local/bin/nlm")
        mock_run.assert_called_once()

    @patch(
        "nlm_installer._run_install_command",
        side_effect=[(False, "erro no uv"), (True, "ok no pipx")],
    )
    @patch(
        "nlm_installer.get_install_strategies",
        return_value=[("uv", ["uv"]), ("pipx", ["pipx"])],
    )
    @patch("nlm_installer.find_nlm_executable", side_effect=[None, "/home/user/.local/bin/nlm"])
    def test_fallback_to_next_strategy_on_failure(self, _mock_find, _mock_strategies, mock_run):
        result = nlm_installer.ensure_nlm_installed()

        self.assertTrue(result["ok"])
        self.assertFalse(result["already_installed"])
        self.assertEqual(result["method"], "pipx")
        self.assertEqual(mock_run.call_count, 2)

    @patch("nlm_installer._run_install_command", return_value=(True, "ok"))
    @patch("nlm_installer.get_install_strategies", return_value=[("uv", ["uv"])])
    @patch("nlm_installer.find_nlm_executable", return_value=None)
    def test_command_succeeds_but_binary_not_found(self, _mock_find, _mock_strategies, _mock_run):
        result = nlm_installer.ensure_nlm_installed()

        self.assertFalse(result["ok"])
        self.assertEqual(len(result["errors"]), 1)
        self.assertIn("não foi encontrado no PATH", result["errors"][0])

    @patch(
        "nlm_installer._run_install_command",
        side_effect=[(False, "erro uv"), (False, "erro pip")],
    )
    @patch(
        "nlm_installer.get_install_strategies",
        return_value=[("uv", ["uv"]), ("pip", ["pip"])],
    )
    @patch("nlm_installer.find_nlm_executable", return_value=None)
    def test_all_strategies_fail(self, _mock_find, _mock_strategies, _mock_run):
        result = nlm_installer.ensure_nlm_installed()

        self.assertFalse(result["ok"])
        self.assertIsNone(result["method"])
        self.assertEqual(len(result["errors"]), 2)
        self.assertIn("erro uv", result["errors"][0])
        self.assertIn("erro pip", result["errors"][1])


if __name__ == "__main__":
    unittest.main()