import unittest
from backend.context_detector import (
    BUNDLE_ID_MAP,
    APP_CATEGORIES,
    APP_ICONS,
    get_frontmost_app,
)

class TestContextDetector(unittest.TestCase):
    def test_bundle_id_mappings(self):
        # IDEs / Code
        self.assertEqual(BUNDLE_ID_MAP["com.google.antigravity-ide"], ("Antigravity", "code", "💻"))
        self.assertEqual(BUNDLE_ID_MAP["com.microsoft.VSCode"], ("VS Code", "code", "💻"))

        # Browsers
        self.assertEqual(BUNDLE_ID_MAP["com.brave.Browser"], ("Brave", "browser", "🌐"))
        self.assertEqual(BUNDLE_ID_MAP["com.apple.Safari"], ("Safari", "browser", "🌐"))

        # AI
        self.assertEqual(BUNDLE_ID_MAP["com.anthropic.claudefordesktop"], ("Claude", "chat", "🤖"))

        # Email
        self.assertEqual(BUNDLE_ID_MAP["com.apple.mail"], ("Mail", "email", "✉️"))

    def test_get_frontmost_app_execution(self):
        # Must return valid app dict without raising exception
        app_info = get_frontmost_app()
        self.assertIsInstance(app_info, dict)
        self.assertIn("name", app_info)
        self.assertIn("category", app_info)
        self.assertIn("icon", app_info)

    def test_get_frontmost_app_prioritizes_active_external_app(self):
        """Ensures active external app from NSWorkspace is chosen over background window list."""
        from unittest.mock import MagicMock, patch
        mock_app = MagicMock()
        mock_app.bundleIdentifier.return_value = "com.brave.Browser"
        mock_app.processIdentifier.return_value = 835
        mock_app.localizedName.return_value = "Brave Browser"

        with patch("backend.context_detector._get_workspace_frontmost_app", return_value=mock_app):
            app_info = get_frontmost_app()
            self.assertEqual(app_info["name"], "Brave")
            self.assertEqual(app_info["bundle_id"], "com.brave.Browser")
            self.assertEqual(app_info["pid"], 835)

    def test_get_frontmost_app_falls_back_when_scriber_frontmost(self):
        """Ensures when Scriber/Electron is frontmost, it inspects WindowServer for the background app."""
        from unittest.mock import MagicMock, patch
        mock_front = MagicMock()
        mock_front.bundleIdentifier.return_value = "com.github.Electron"
        mock_front.processIdentifier.return_value = 99999
        mock_front.localizedName.return_value = "Electron"

        mock_target = MagicMock()
        mock_target.bundleIdentifier.return_value = "com.brave.Browser"
        mock_target.localizedName.return_value = "Brave Browser"

        mock_windows = [
            {"kCGWindowLayer": 0, "kCGWindowOwnerPID": 99999, "kCGWindowOwnerName": "Electron"},
            {"kCGWindowLayer": 0, "kCGWindowOwnerPID": 835, "kCGWindowOwnerName": "Brave Browser"},
        ]

        with patch("backend.context_detector._get_workspace_frontmost_app", return_value=mock_front), \
             patch("backend.context_detector.Quartz.CGWindowListCopyWindowInfo", return_value=mock_windows), \
             patch("backend.context_detector._get_running_app") as mock_run_app:
            mock_run_app.side_effect = lambda pid: mock_target if pid == 835 else mock_front

            app_info = get_frontmost_app()
            self.assertEqual(app_info["name"], "Brave")
            self.assertEqual(app_info["bundle_id"], "com.brave.Browser")
            self.assertEqual(app_info["pid"], 835)

if __name__ == "__main__":
    unittest.main()
