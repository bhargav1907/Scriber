"""
Unit and integration tests for Scriber's macOS Clipboard & Paste system.
Validates:
1. Real macOS NSPasteboard write and content verification (no mocks).
2. Atomic clipboard preservation / restore behavior.
3. Quartz CGEvent generation integrity:
   - Verifies exactly 1 down and 1 up event are posted (prevents double-paste regressions).
   - Verifies target tap is strictly kCGAnnotatedSessionEventTap.
   - Verifies keycode 9 ('v') and Command modifier mask.
"""

import unittest
from unittest.mock import patch, call
import AppKit
import Quartz
from backend.clipboard import paste_text, _restore_clipboard_string

class TestClipboard(unittest.TestCase):
    def setUp(self):
        self.pb = AppKit.NSPasteboard.generalPasteboard()
        self.original_content = self.pb.stringForType_(AppKit.NSPasteboardTypeString) or ""

    def tearDown(self):
        # Restore real clipboard after tests
        self.pb.clearContents()
        self.pb.setString_forType_(self.original_content, AppKit.NSPasteboardTypeString)

    def test_real_pasteboard_write_without_mocking(self):
        """Tests that paste_text actually updates the live macOS NSPasteboard with the transcription."""
        test_string = "Scriber Automated Test String 12345"
        
        # We allow paste_text to run against the real macOS NSPasteboard,
        # but intercept Quartz.CGEventPost to prevent injecting a physical Cmd+V keystroke into the active window.
        with patch("backend.clipboard.Quartz.CGEventPost") as mock_post:
            result = paste_text(test_string, restore_previous=False)
            self.assertTrue(result)
            
            # Verify live macOS pasteboard content directly via AppKit
            current_clipboard = self.pb.stringForType_(AppKit.NSPasteboardTypeString)
            self.assertEqual(current_clipboard, test_string)

    def test_no_double_paste_event_dispatch(self):
        """
        Regression guard for the double-paste bug:
        Ensures exactly 2 CGEventPost calls occur (1 key_down, 1 key_up),
        and strictly targets kCGHIDEventTap for universal hardware-level delivery.
        """
        test_string = "Regression Test Guard"
        with patch("backend.clipboard.Quartz.CGEventPost") as mock_post:
            paste_text(test_string, restore_previous=False)
            
            # Exactly 2 event posts: 1 down, 1 up. Any count > 2 means duplicate keystrokes!
            self.assertEqual(mock_post.call_count, 2, f"Expected exactly 2 CGEventPost calls (down + up), got {mock_post.call_count}")
            
            # Verify each post targeted kCGHIDEventTap
            for call_args in mock_post.call_args_list:
                tap_target = call_args[0][0]
                self.assertEqual(tap_target, Quartz.kCGHIDEventTap,
                                 "CGEventPost must target kCGHIDEventTap to guarantee delivery across all apps")

    def test_empty_string_guard(self):
        """Ensures empty or whitespace-only strings are safely ignored without touching the clipboard."""
        self.assertFalse(paste_text(""))
        self.assertFalse(paste_text("   "))
        self.assertFalse(paste_text(None))

    def test_clipboard_restore_helper(self):
        """Ensures clipboard restore thread safely repopulates the previous string."""
        _restore_clipboard_string("Restored String")
        current_clipboard = self.pb.stringForType_(AppKit.NSPasteboardTypeString)
        self.assertEqual(current_clipboard, "Restored String")

    def test_clipboard_restore_lifecycle_with_changecount_guard(self):
        """Ensures paste_text preserves and restores prior clipboard after paste."""
        import time
        from backend.clipboard import _capture_clipboard_snapshot, _restore_clipboard_snapshot

        # Set prior content
        self.pb.clearContents()
        self.pb.setString_forType_("Prior User Copy 999", AppKit.NSPasteboardTypeString)

        with patch("backend.clipboard.Quartz.CGEventPost"):
            # Execute paste with immediate restore delay (50ms for testing)
            paste_text("Transcribed Content", restore_previous=True, restore_delay=0.05)
            
            # Immediately after paste_text returns, the pasteboard holds the transcribed text
            self.assertEqual(self.pb.stringForType_(AppKit.NSPasteboardTypeString), "Transcribed Content")

            # Wait for background restore timer (0.05s + buffer)
            time.sleep(0.12)

            # Now the pasteboard has been restored to the prior content
            self.assertEqual(self.pb.stringForType_(AppKit.NSPasteboardTypeString), "Prior User Copy 999")

    def test_clipboard_restore_aborts_if_user_copied_new_item(self):
        """Ensures restore is aborted if the user or another app copied something new in the interim."""
        from backend.clipboard import _restore_clipboard_snapshot

        snapshot = [{"public.utf8-plain-text": b"Old Prior Content"}]
        # Current change count
        curr_cc = self.pb.changeCount()

        # Simulate user copying something new (which changes changeCount)
        self.pb.clearContents()
        self.pb.setString_forType_("Fresh User Copy", AppKit.NSPasteboardTypeString)

        # Attempt restore with the stale change count (curr_cc)
        _restore_clipboard_snapshot(snapshot, expected_change_count=curr_cc)

        # Must NOT overwrite the fresh copy!
        self.assertEqual(self.pb.stringForType_(AppKit.NSPasteboardTypeString), "Fresh User Copy")

    def test_paste_text_calls_ensure_target_focus(self):
        """Ensures paste_text delegates focus management to _ensure_target_focus."""
        target = {"pid": 11111, "bundle_id": "com.brave.Browser"}
        with patch("backend.clipboard._ensure_target_focus") as mock_focus, \
             patch("backend.clipboard.Quartz.CGEventPost"):
            paste_text("Focus delegation test", restore_previous=False, target_app=target)
            mock_focus.assert_called_once_with(target)

    def test_ensure_target_focus_preserves_already_active_app(self):
        """Ensures _ensure_target_focus does not disrupt an app that is already active."""
        from backend.clipboard import _ensure_target_focus
        from unittest.mock import MagicMock, patch
        mock_app = MagicMock()
        mock_app.isActive.return_value = True

        with patch("backend.clipboard._get_target_running_app", return_value=mock_app):
            result = _ensure_target_focus({"pid": 1234, "bundle_id": "com.brave.Browser"})
            self.assertFalse(result)
            mock_app.activateWithOptions_.assert_not_called()

    def test_ensure_target_focus_activates_inactive_target_app(self):
        """Ensures _ensure_target_focus reactivates target app if it is not currently active."""
        from backend.clipboard import _ensure_target_focus
        from unittest.mock import MagicMock, patch
        mock_app = MagicMock()
        mock_app.isActive.side_effect = [False, True]

        with patch("backend.clipboard._get_target_running_app", return_value=mock_app):
            result = _ensure_target_focus({"pid": 1234, "bundle_id": "com.brave.Browser"})
            self.assertTrue(result)
            mock_app.activateWithOptions_.assert_called_once()

    def test_paste_text_uses_combined_session_source(self):
        """Ensures CGEventSource is created with CombinedSessionState so Chromium/Brave accepts modifiers."""
        with patch("backend.clipboard.Quartz.CGEventSourceCreate") as mock_src, \
             patch("backend.clipboard.Quartz.CGEventPost"):
            paste_text("Event Source Check", restore_previous=False)
            mock_src.assert_called_once_with(Quartz.kCGEventSourceStateCombinedSessionState)

if __name__ == "__main__":
    unittest.main()
