import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

SCRIPTS_DIR = Path(__file__).resolve().parents[1] / "skills" / "sync-notebook" / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

import nlm_auth  # noqa: E402


def _mock_completed_process(returncode: int, stdout: str = "", stderr: str = "") -> MagicMock:
    proc = MagicMock(spec=subprocess.CompletedProcess)
    proc.returncode = returncode
    proc.stdout = stdout
    proc.stderr = stderr
    return proc


class TestNlmAuth(unittest.TestCase):
    # --- 1. Verificação de sessão (check_auth) ---

    @patch("nlm_auth.subprocess.run")
    def test_check_auth_returns_true_when_session_is_valid(self, mock_run):
        mock_run.return_value = _mock_completed_process(0, stdout="Status: configured")

        is_valid, output = nlm_auth.check_auth("/usr/local/bin/nlm")

        self.assertTrue(is_valid)
        self.assertEqual(output, "Status: configured")
        mock_run.assert_called_once_with(
            ["/usr/local/bin/nlm", "login", "--check"],
            capture_output=True,
            text=True,
            check=False,
        )

    @patch("nlm_auth.subprocess.run")
    def test_check_auth_returns_false_when_session_is_missing_or_expired(self, mock_run):
        mock_run.return_value = _mock_completed_process(1, stderr="Not authenticated")

        is_valid, output = nlm_auth.check_auth("/usr/local/bin/nlm")

        self.assertFalse(is_valid)
        self.assertEqual(output, "Not authenticated")

    @patch("nlm_auth.subprocess.run", side_effect=FileNotFoundError("nlm não encontrado"))
    def test_check_auth_handles_os_error(self, _mock_run):
        is_valid, output = nlm_auth.check_auth("/caminho/invalido/nlm")

        self.assertFalse(is_valid)
        self.assertIn("nlm não encontrado", output)

    # --- 2. Login interativo (run_interactive_login) ---

    @patch("nlm_auth.subprocess.run")
    def test_run_interactive_login_uses_storage_flag_and_succeeds(self, mock_run):
        mock_run.return_value = _mock_completed_process(0, stdout="Login successful")

        success, output = nlm_auth.run_interactive_login("/usr/local/bin/nlm")

        self.assertTrue(success)
        self.assertEqual(output, "Login successful")
        mock_run.assert_called_once_with(
            ["/usr/local/bin/nlm", "login", "--storage", "protected"],
            capture_output=True,
            text=True,
            check=False,
        )

    @patch("nlm_auth.subprocess.run")
    def test_run_interactive_login_returns_false_on_failure(self, mock_run):
        mock_run.return_value = _mock_completed_process(1, stderr="Browser closed")

        success, output = nlm_auth.run_interactive_login("/usr/local/bin/nlm", storage="file")

        self.assertFalse(success)
        self.assertEqual(output, "Browser closed")
        mock_run.assert_called_once_with(
            ["/usr/local/bin/nlm", "login", "--storage", "file"],
            capture_output=True,
            text=True,
            check=False,
        )

    # --- 3. Orquestração (ensure_authenticated) ---

    @patch("nlm_auth.run_interactive_login")
    @patch("nlm_auth.check_auth", return_value=(True, "configured"))
    def test_already_authenticated_skips_login(self, _mock_check, mock_login):
        result = nlm_auth.ensure_authenticated("/usr/local/bin/nlm", auto_login=False)

        self.assertTrue(result["ok"])
        self.assertTrue(result["authenticated"])
        self.assertFalse(result["auth_required"])
        self.assertFalse(result["login_performed"])
        self.assertIsNone(result["command"])
        mock_login.assert_not_called()

    @patch("nlm_auth.run_interactive_login")
    @patch("nlm_auth.check_auth", return_value=(False, "not_configured"))
    def test_not_authenticated_without_auto_login_returns_auth_required(
        self, _mock_check, mock_login
    ):
        result = nlm_auth.ensure_authenticated("/usr/local/bin/nlm", auto_login=False)

        self.assertFalse(result["ok"])
        self.assertFalse(result["authenticated"])
        self.assertTrue(result["auth_required"])
        self.assertFalse(result["login_performed"])
        self.assertEqual(result["command"], "nlm login --storage protected")
        self.assertEqual(result["details"], "not_configured")
        mock_login.assert_not_called()

    @patch("nlm_auth.run_interactive_login", return_value=(True, "Login OK"))
    @patch("nlm_auth.check_auth", side_effect=[(False, "stale"), (True, "configured")])
    def test_auto_login_succeeds_and_revalidates_session(self, mock_check, mock_login):
        result = nlm_auth.ensure_authenticated("/usr/local/bin/nlm", auto_login=True)

        self.assertTrue(result["ok"])
        self.assertTrue(result["authenticated"])
        self.assertFalse(result["auth_required"])
        self.assertTrue(result["login_performed"])
        self.assertIsNone(result["command"])
        mock_login.assert_called_once_with("/usr/local/bin/nlm", storage="protected")
        self.assertEqual(mock_check.call_count, 2)

    @patch("nlm_auth.run_interactive_login", return_value=(False, "Timeout no login"))
    @patch("nlm_auth.check_auth", return_value=(False, "not_configured"))
    def test_auto_login_failure_returns_error(self, mock_check, mock_login):
        result = nlm_auth.ensure_authenticated("/usr/local/bin/nlm", auto_login=True)

        self.assertFalse(result["ok"])
        self.assertFalse(result["authenticated"])
        self.assertTrue(result["auth_required"])
        self.assertFalse(result["login_performed"])
        self.assertEqual(result["command"], "nlm login --storage protected")
        self.assertIn("Timeout no login", result["details"])
        mock_login.assert_called_once()
        mock_check.assert_called_once()

    @patch("nlm_auth.run_interactive_login", return_value=(True, "Login finalizado"))
    @patch("nlm_auth.check_auth", side_effect=[(False, "not_configured"), (False, "still_invalid")])
    def test_auto_login_succeeds_but_recheck_still_fails(self, mock_check, _mock_login):
        result = nlm_auth.ensure_authenticated("/usr/local/bin/nlm", auto_login=True)

        self.assertFalse(result["ok"])
        self.assertFalse(result["authenticated"])
        self.assertTrue(result["auth_required"])
        self.assertTrue(result["login_performed"])
        self.assertIn("still_invalid", result["details"])
        self.assertEqual(mock_check.call_count, 2)


if __name__ == "__main__":
    unittest.main()