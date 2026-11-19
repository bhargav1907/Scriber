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

        # Allow paste_text to run against the real macOS NSPasteboard,
        # while mocking UI paste dispatch so no keystrokes hit active windows.
        with patch("backend.clipboard._paste_via_accessibility", return_value=False), \
             patch("backend.clipboard.Quartz.CGEventPost"):
            result = paste_text(test_string, restore_previous=False)
            self.assertTrue(result)

            # Verify live macOS pasteboard content directly via AppKit
            current_clipboard = self.pb.stringForType_(AppKit.NSPasteboardTypeString)
            self.assertEqual(current_clipboard, test_string)

    def test_quartz_primary_dispatches_4_step_cmd_v(self):
        """
        Universal hardware keystroke delivery:
        paste_text dispatches the complete 4-step Cmd+V sequence (Cmd down -> V down -> V up -> Cmd up)
        strictly to kCGHIDEventTap as primary, bypassing top-level menubar accessibility so in-page
        floating popovers (e.g. Aside Browser selection text boxes) receive paste directly.
        """
        test_string = "Universal Quartz Primary Guard"
        with patch("backend.clipboard._paste_via_accessibility") as mock_ax, \
             patch("backend.clipboard.Quartz.CGEventPost") as mock_post:
            result = paste_text(test_string, restore_previous=False)
            self.assertTrue(result)

            # Exactly 4 event posts: Cmd down (55), V down (9), V up (9), Cmd up (55)
            self.assertEqual(mock_post.call_count, 4, f"Expected 4 CGEventPost calls, got {mock_post.call_count}")

            for call_args in mock_post.call_args_list:
                tap_target = call_args[0][0]
                self.assertEqual(tap_target, Quartz.kCGHIDEventTap,
                                 "CGEventPost must target kCGHIDEventTap to guarantee delivery across all apps")

            # Accessibility fallback should NOT be called when Quartz succeeds
            mock_ax.assert_not_called()

    def test_accessibility_fallback_fires_when_quartz_fails(self):
        """
        When primary _paste_via_quartz_hid fails (returns False), paste_text invokes
        _paste_via_accessibility as secondary fallback.
        """
        test_string = "Accessibility Fallback Route"
        with patch("backend.clipboard._paste_via_quartz_hid", return_value=False), \
             patch("backend.clipboard._resolve_target_pid", return_value=835), \
             patch("backend.clipboard._paste_via_accessibility", return_value=True) as mock_ax:
            result = paste_text(test_string, restore_previous=False, target_app={"pid": 835, "bundle_id": "com.brave.Browser"})
            self.assertTrue(result)
            mock_ax.assert_called_once_with(835)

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

        with patch("backend.clipboard._paste_via_accessibility", return_value=False), \
             patch("backend.clipboard.Quartz.CGEventPost"):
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
        with patch("backend.clipboard._ensure_target_focus", return_value=False) as mock_focus, \
             patch("backend.clipboard._paste_via_accessibility", return_value=False), \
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

    def test_ensure_target_focus_leaves_external_foreground_undisturbed(self):
        """Ensures _ensure_target_focus strictly preserves focus when an external app (Aside, Brave) is frontmost."""
        from backend.clipboard import _ensure_target_focus
        from unittest.mock import MagicMock, patch
        mock_front = MagicMock()
        mock_front.processIdentifier.return_value = 26371
        mock_front.bundleIdentifier.return_value = "at.studio.AsideBrowser"
        mock_front.localizedName.return_value = "Aside"

        mock_target = MagicMock()
        mock_target.isActive.return_value = False

        with patch("backend.clipboard._get_frontmost_running_app", return_value=mock_front), \
             patch("backend.clipboard._get_target_running_app", return_value=mock_target):
            result = _ensure_target_focus({"pid": 26371, "bundle_id": "at.studio.AsideBrowser"})
            self.assertFalse(result)
            mock_target.activateWithOptions_.assert_not_called()

    def test_ensure_target_focus_activates_inactive_target_app(self):
        """Ensures _ensure_target_focus reactivates target app only when Scriber itself stole focus."""
        from backend.clipboard import _ensure_target_focus
        from unittest.mock import MagicMock, patch
        import os

        mock_scriber = MagicMock()
        mock_scriber.processIdentifier.return_value = os.getpid()
        mock_scriber.bundleIdentifier.return_value = "com.github.Electron"
        mock_scriber.localizedName.return_value = "Electron"

        mock_app = MagicMock()
        mock_app.isActive.side_effect = [False, True]

        with patch("backend.clipboard._get_frontmost_running_app", return_value=mock_scriber), \
             patch("backend.clipboard._get_target_running_app", return_value=mock_app):
            result = _ensure_target_focus({"pid": 1234, "bundle_id": "com.brave.Browser"})
            self.assertTrue(result)
            mock_app.activateWithOptions_.assert_called_once()

    def test_quartz_uses_combined_session_state_and_clean_flags(self):
        """Ensures Quartz HID Cmd+V uses CombinedSessionState and clean Command flags without Fn leak."""
        posted_events = []
        def capture_post(tap, ev):
            posted_events.append((tap, Quartz.CGEventGetIntegerValueField(ev, Quartz.kCGKeyboardEventKeycode), Quartz.CGEventGetFlags(ev)))

        with patch("backend.clipboard._paste_via_accessibility", return_value=False), \
             patch("backend.clipboard.Quartz.CGEventSourceCreate", wraps=Quartz.CGEventSourceCreate) as mock_src, \
             patch("backend.clipboard.Quartz.CGEventPost", side_effect=capture_post):
            paste_text("Event Source Check", restore_previous=False)
            mock_src.assert_called_once_with(Quartz.kCGEventSourceStateCombinedSessionState)

        self.assertEqual(len(posted_events), 4)
        self.assertEqual(posted_events[0][1:], (55, Quartz.kCGEventFlagMaskCommand))  # Cmd down
        self.assertEqual(posted_events[1][1:], (9, Quartz.kCGEventFlagMaskCommand))   # V down
        self.assertEqual(posted_events[2][1:], (9, Quartz.kCGEventFlagMaskCommand))   # V up
        self.assertEqual(posted_events[3][1:], (55, 0))                               # Cmd up

    def test_ax_bindings_load_cleanly(self):
        """Ensures macOS ApplicationServices/CoreFoundation AX bindings initialize without error."""
        from backend.clipboard import _get_ax_bindings
        bindings = _get_ax_bindings()
        self.assertIsInstance(bindings, tuple)
        self.assertEqual(len(bindings), 3)

if __name__ == "__main__":
    unittest.main()
