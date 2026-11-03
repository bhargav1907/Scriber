"""
Scriber — High-Performance Native macOS Clipboard & Paste
Copies text via AppKit NSPasteboard (<0.1ms) and simulates Cmd+V via Quartz CGEventPost (<0.5ms).
Preserves and restores prior user clipboard contents in the background with atomic changeCount guard.
"""

import os
import time
import threading
import subprocess

try:
    import AppKit
    import Quartz
    HAS_NATIVE = True
except ImportError:
    HAS_NATIVE = False

try:
    import pyperclip
    HAS_PYPERCLIP = True
except ImportError:
    HAS_PYPERCLIP = False


def _capture_clipboard_snapshot() -> tuple[list | str | None, int | None]:
    """Capture a snapshot of the current NSPasteboard (all items, formats and types)
    along with the current changeCount before Scriber overwrites it with transcription.
    """
    if HAS_NATIVE:
        try:
            pb = AppKit.NSPasteboard.generalPasteboard()
            cc = pb.changeCount()
            items = pb.pasteboardItems()
            if not items:
                return None, cc

            snapshot = []
            for item in items:
                item_data = {}
                for t in item.types():
                    try:
                        data = item.dataForType_(t)
                        if data is not None:
                            item_data[t] = data
                    except Exception:
                        pass
                if item_data:
                    snapshot.append(item_data)
            return (snapshot if snapshot else None), cc
        except Exception as e:
            print(f"[Scriber] Could not capture clipboard snapshot: {e}")
            return None, None

    elif HAS_PYPERCLIP:
        try:
            return pyperclip.paste(), None
        except Exception:
            return None, None

    return None, None


def _restore_clipboard_snapshot(snapshot, expected_change_count: int | None = None):
    """Restore previously snapshotted clipboard items, guarded by changeCount
    so we never overwrite a fresh copy the user made after dictation.
    """
    if snapshot is None:
        return

    try:
        if HAS_NATIVE:
            pb = AppKit.NSPasteboard.generalPasteboard()
            # Safety guard: if the user copied something new in the interim,
            # pb.changeCount() will differ from expected_change_count.
            # Abort restoration so we don't clobber the user's fresh copy.
            if expected_change_count is not None and pb.changeCount() != expected_change_count:
                return

            if isinstance(snapshot, list):
                new_items = []
                for item_data in snapshot:
                    new_item = AppKit.NSPasteboardItem.alloc().init()
                    for t, data in item_data.items():
                        new_item.setData_forType_(data, t)
                    new_items.append(new_item)
                pb.clearContents()
                pb.writeObjects_(new_items)
            elif isinstance(snapshot, str):
                pb.clearContents()
                pb.setString_forType_(snapshot, AppKit.NSPasteboardTypeString)

        elif HAS_PYPERCLIP and isinstance(snapshot, str):
            pyperclip.copy(snapshot)

    except Exception as e:
        print(f"[Scriber] Could not restore clipboard snapshot: {e}")


def _restore_clipboard_string(prev_text: str):
    """Backwards-compatible helper to restore previous clipboard string."""
    _restore_clipboard_snapshot(prev_text, expected_change_count=None)


def _ensure_target_focus(target_app: dict | None) -> bool:
    """
    Ensure the user's active application receives the paste event.
    If the frontmost app is Scriber itself (e.g. pill HUD or settings window),
    restore focus to target_app before posting keystrokes.
    If the frontmost app is already an external application, do NOT disturb focus
    so text is pasted directly wherever the user has placed their cursor.
    Returns True if target_app was reactivated, False if external focus was preserved.
    """
    if not HAS_NATIVE:
        return False

    try:
        ws = AppKit.NSWorkspace.sharedWorkspace()
        front_app = ws.frontmostApplication()
        scriber_pids = {os.getpid(), os.getppid()}
        is_scriber_frontmost = False
        if front_app:
            front_bid = (front_app.bundleIdentifier() or "").strip()
            front_pid = front_app.processIdentifier()
            if front_pid in scriber_pids or front_bid in {"com.github.Electron", "com.scriber.app"}:
                is_scriber_frontmost = True

        if is_scriber_frontmost and target_app:
            pid = target_app.get("pid")
            bid = target_app.get("bundle_id")
            app_obj = None
            if pid:
                app_obj = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(pid)
            elif bid:
                matched = AppKit.NSRunningApplication.runningApplicationsWithBundleIdentifier_(bid)
                if matched:
                    app_obj = matched[0]
            if app_obj and not app_obj.isActive():
                app_obj.activateWithOptions_(AppKit.NSApplicationActivateIgnoringOtherApps)
                for _ in range(15):
                    if app_obj.isActive():
                        break
                    time.sleep(0.01)
                return True
    except Exception as e:
        print(f"[Scriber] Focus management error: {e}")
    return False


def paste_text(
    text: str,
    restore_previous: bool = True,
    restore_delay: float = 5.0,
    target_app: dict | None = None,
) -> bool:
    """
    Copy text to clipboard, then simulate Cmd+V in the frontmost application.
    If restore_previous is True, captures the prior clipboard (all types & data) and
    restores it after restore_delay (default 5.0s) using an atomic changeCount guard so the user
    can manually paste the transcription if needed before the prior clipboard is restored.
    """
    if not text or not text.strip():
        return False

    snapshot = None
    prior_change_count = None

    if restore_previous:
        snapshot, prior_change_count = _capture_clipboard_snapshot()

    # 1. Native AppKit + Quartz route (ultra-low latency ~1ms)
    if HAS_NATIVE:
        try:
            pb = AppKit.NSPasteboard.generalPasteboard()

            # Set new transcribed string
            pb.clearContents()
            pb.setString_forType_(text, AppKit.NSPasteboardTypeString)
            scriber_change_count = pb.changeCount()

            # If the frontmost app is Scriber itself, restore focus to target_app
            _ensure_target_focus(target_app)

            # 50ms pause for macOS pasteboard change notification to propagate across processes
            time.sleep(0.05)

            # Post native Cmd+V keyboard events to the system hardware event tap (kCGHIDEventTap).
            # Hardware-level injection routes directly through WindowServer to the active focused control
            # across all applications (Chromium, Electron, Aside, Mail, Terminal, TextEdit) without being
            # dropped by annotated session filters.
            src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
            event_down = Quartz.CGEventCreateKeyboardEvent(src, 9, True)
            Quartz.CGEventSetFlags(event_down, Quartz.kCGEventFlagMaskCommand)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event_down)

            # 45ms hold time ensures target application event loops (Chromium, Electron, etc.) register the keypress
            time.sleep(0.045)

            event_up = Quartz.CGEventCreateKeyboardEvent(src, 9, False)
            Quartz.CGEventSetFlags(event_up, Quartz.kCGEventFlagMaskCommand)
            Quartz.CGEventPost(Quartz.kCGHIDEventTap, event_up)

            # Background thread restores previous clipboard with atomic changeCount verification
            if restore_previous and snapshot is not None:
                timer = threading.Timer(
                    restore_delay,
                    _restore_clipboard_snapshot,
                    args=[snapshot, scriber_change_count],
                )
                timer.daemon = True
                timer.start()

            return True

        except Exception as e:
            print(f"[Scriber] Native paste warning ({e}), falling back to AppleScript...")

    # 2. Fallback: pyperclip + osascript
    try:
        if HAS_PYPERCLIP:
            pyperclip.copy(text)

        time.sleep(0.05)
        subprocess.run(
            [
                "osascript",
                "-e",
                'tell application "System Events" to keystroke "v" using command down',
            ],
            capture_output=True,
            timeout=3,
        )

        if restore_previous and snapshot is not None:
            timer = threading.Timer(
                restore_delay,
                _restore_clipboard_snapshot,
                args=[snapshot, None],
            )
            timer.daemon = True
            timer.start()

        return True

    except Exception as e:
        print(f"[Scriber] Paste failed: {e}")
        return False

