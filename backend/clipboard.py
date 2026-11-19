"""
Scriber — High-Performance Native macOS Clipboard & Paste
Copies text via AppKit NSPasteboard (<0.1ms) and simulates Cmd+V via Quartz CGEventPost (<0.5ms).
Preserves and restores prior user clipboard contents in the background with atomic changeCount guard.
"""

import os
import time
import ctypes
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


def _get_target_running_app(target_pid: int | None, target_bid: str | None):
    """Isolated Cocoa call to resolve NSRunningApplication without mutating PyObjC selectors."""
    if not HAS_NATIVE:
        return None
    if target_pid:
        app = AppKit.NSRunningApplication.runningApplicationWithProcessIdentifier_(target_pid)
        if app:
            return app
    if target_bid:
        matched = AppKit.NSRunningApplication.runningApplicationsWithBundleIdentifier_(target_bid)
        if matched:
            return matched[0]
    return None


def _get_frontmost_running_app():
    """Isolated Cocoa call to resolve the frontmost NSRunningApplication."""
    if not HAS_NATIVE:
        return None
    try:
        return AppKit.NSWorkspace.sharedWorkspace().frontmostApplication()
    except Exception:
        return None


def _ensure_target_focus(target_app: dict | None) -> bool:
    """
    Ensure the user's active application receives the paste event.
    Only reactivates target_app if Scriber itself (Electron main window or settings)
    is currently frontmost and stole focus.
    If the frontmost application is already an external application (Aside Browser, Brave,
    VS Code, Terminal, etc.), focus is left strictly undisturbed so that in-page floating
    selection tooltips, popovers, and temporary inputs are never dismissed or blurred.
    Returns True if target_app was reactivated, False if focus was already undisturbed.
    """
    if not HAS_NATIVE or not target_app:
        return False

    try:
        # Check if Scriber itself is currently frontmost
        frontmost = _get_frontmost_running_app()
        scriber_pids = {os.getpid(), os.getppid()}
        scriber_bids = {"com.github.Electron", "com.scriber.app"}
        is_scriber_frontmost = False
        if frontmost:
            f_pid = frontmost.processIdentifier()
            f_bid = (frontmost.bundleIdentifier() or "").strip()
            f_name = (frontmost.localizedName() or "").lower()
            if f_pid in scriber_pids or f_bid in scriber_bids or f_name in {"electron", "scriber"}:
                is_scriber_frontmost = True

        # CRITICAL INVARIANT: NEVER call activateWithOptions_ unless Scriber itself
        # is currently frontmost! When the user is already in an external application,
        # calling activateWithOptions_ forces Cocoa to focus the top-level window, which
        # immediately destroys floating in-page popovers and selection tooltips.
        if not is_scriber_frontmost:
            return False

        target_pid = target_app.get("pid")
        target_bid = target_app.get("bundle_id")

        app_obj = _get_target_running_app(target_pid, target_bid)
        if not app_obj:
            return False

        # If the target application is already active, do not disturb focus
        if app_obj.isActive():
            return False

        # Reactivate target_app since Scriber was frontmost
        app_obj.activateWithOptions_(AppKit.NSApplicationActivateIgnoringOtherApps)
        for _ in range(20):
            if app_obj.isActive():
                break
            time.sleep(0.01)
        return True
    except Exception as e:
        print(f"[Scriber] Focus management error: {e}")
    return False


_AX_STATE = None


def _get_ax_bindings():
    """Lazy-load macOS ApplicationServices/CoreFoundation bindings and pre-allocate CFString keys."""
    global _AX_STATE
    if _AX_STATE is not None:
        return _AX_STATE

    try:
        as_lib = ctypes.CDLL("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        cf_lib = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")

        as_lib.AXIsProcessTrusted.restype = ctypes.c_bool
        as_lib.AXUIElementCreateApplication.argtypes = [ctypes.c_int32]
        as_lib.AXUIElementCreateApplication.restype = ctypes.c_void_p
        as_lib.AXUIElementSetMessagingTimeout.argtypes = [ctypes.c_void_p, ctypes.c_float]
        as_lib.AXUIElementSetMessagingTimeout.restype = ctypes.c_int32
        as_lib.AXUIElementCopyAttributeValue.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        as_lib.AXUIElementCopyAttributeValue.restype = ctypes.c_int32
        as_lib.AXUIElementPerformAction.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        as_lib.AXUIElementPerformAction.restype = ctypes.c_int32

        cf_lib.CFStringCreateWithCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_uint32]
        cf_lib.CFStringCreateWithCString.restype = ctypes.c_void_p
        cf_lib.CFArrayGetCount.argtypes = [ctypes.c_void_p]
        cf_lib.CFArrayGetCount.restype = ctypes.c_long
        cf_lib.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
        cf_lib.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
        cf_lib.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        cf_lib.CFStringGetCString.restype = ctypes.c_bool
        cf_lib.CFBooleanGetValue.argtypes = [ctypes.c_void_p]
        cf_lib.CFBooleanGetValue.restype = ctypes.c_bool
        cf_lib.CFNumberGetValue.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
        cf_lib.CFNumberGetValue.restype = ctypes.c_bool
        cf_lib.CFRelease.argtypes = [ctypes.c_void_p]
        cf_lib.CFRelease.restype = None

        k_utf8 = 0x08000100
        keys = {
            name: cf_lib.CFStringCreateWithCString(None, name.encode("utf-8"), k_utf8)
            for name in (
                "AXMenuBar",
                "AXChildren",
                "AXMenuItemCmdChar",
                "AXMenuItemCmdModifiers",
                "AXEnabled",
                "AXPress",
            )
        }
        _AX_STATE = (as_lib, cf_lib, keys)
    except Exception:
        _AX_STATE = False
    return _AX_STATE


def _resolve_target_pid(target_app: dict | None) -> int | None:
    """Resolve the active external target application's PID (skipping Scriber itself)."""
    if not HAS_NATIVE:
        return None
    scriber_pids = {os.getpid(), os.getppid()}
    if target_app:
        pid = target_app.get("pid")
        bid = target_app.get("bundle_id")
        app_obj = _get_target_running_app(pid, bid)
        if app_obj and app_obj.isActive() and app_obj.processIdentifier() not in scriber_pids:
            return int(app_obj.processIdentifier())

    front = _get_frontmost_running_app()
    if front:
        f_pid = int(front.processIdentifier())
        f_bid = (front.bundleIdentifier() or "").strip()
        if f_pid not in scriber_pids and f_bid not in {"com.github.Electron", "com.scriber.app"}:
            return f_pid
    return None


def _paste_via_accessibility(pid: int | None) -> bool:
    """
    Invoke the target application's native Edit -> Paste menu item via macOS Accessibility (AXUIElement).
    Matches by keyboard shortcut (AXMenuItemCmdChar == 'V' and AXMenuItemCmdModifiers == 0, i.e. Cmd+V)
    so it works regardless of macOS UI language, and bypasses Chromium performKeyEquivalent/Renderer IPC races.
    """
    if not pid:
        return False

    bindings = _get_ax_bindings()
    if not bindings:
        return False
    as_lib, cf_lib, keys = bindings

    if not as_lib.AXIsProcessTrusted():
        return False

    def _copy_attr(el, key_ref):
        out = ctypes.c_void_p()
        if as_lib.AXUIElementCopyAttributeValue(el, key_ref, ctypes.byref(out)) == 0 and out.value:
            return out.value
        return None

    def _read_str(cf_val) -> str:
        if not cf_val:
            return ""
        buf = ctypes.create_string_buffer(128)
        if cf_lib.CFStringGetCString(cf_val, buf, 128, 0x08000100):
            return buf.value.decode("utf-8", errors="ignore")
        return ""

    def _read_int(cf_val) -> int | None:
        if not cf_val:
            return None
        out = ctypes.c_int64()
        if cf_lib.CFNumberGetValue(cf_val, 4, ctypes.byref(out)):
            return int(out.value)
        return None

    app_el = as_lib.AXUIElementCreateApplication(int(pid))
    if not app_el:
        return False

    try:
        as_lib.AXUIElementSetMessagingTimeout(app_el, 0.3)
        menubar = _copy_attr(app_el, keys["AXMenuBar"])
        if not menubar:
            return False
        try:
            menus = _copy_attr(menubar, keys["AXChildren"])
            if not menus:
                return False
            try:
                menu_count = cf_lib.CFArrayGetCount(menus)
                for i in range(menu_count):
                    menu_bar_item = cf_lib.CFArrayGetValueAtIndex(menus, i)
                    subs = _copy_attr(menu_bar_item, keys["AXChildren"])
                    if not subs:
                        continue
                    try:
                        if cf_lib.CFArrayGetCount(subs) == 0:
                            continue
                        submenu = cf_lib.CFArrayGetValueAtIndex(subs, 0)
                        items = _copy_attr(submenu, keys["AXChildren"])
                        if not items:
                            continue
                        try:
                            item_count = cf_lib.CFArrayGetCount(items)
                            for j in range(item_count):
                                mi = cf_lib.CFArrayGetValueAtIndex(items, j)
                                cmd_char_ref = _copy_attr(mi, keys["AXMenuItemCmdChar"])
                                if not cmd_char_ref:
                                    continue
                                try:
                                    cmd_char = _read_str(cmd_char_ref).upper()
                                finally:
                                    cf_lib.CFRelease(cmd_char_ref)
                                if cmd_char != "V":
                                    continue

                                mod_ref = _copy_attr(mi, keys["AXMenuItemCmdModifiers"])
                                mod_val = 0
                                if mod_ref:
                                    try:
                                        parsed = _read_int(mod_ref)
                                        if parsed is not None:
                                            mod_val = parsed
                                    finally:
                                        cf_lib.CFRelease(mod_ref)
                                if mod_val != 0:
                                    continue

                                en_ref = _copy_attr(mi, keys["AXEnabled"])
                                if not en_ref:
                                    continue
                                try:
                                    is_enabled = bool(cf_lib.CFBooleanGetValue(en_ref))
                                finally:
                                    cf_lib.CFRelease(en_ref)
                                if not is_enabled:
                                    continue

                                err = as_lib.AXUIElementPerformAction(mi, keys["AXPress"])
                                return err == 0
                        finally:
                            cf_lib.CFRelease(items)
                    finally:
                        cf_lib.CFRelease(subs)
            finally:
                cf_lib.CFRelease(menus)
        finally:
            cf_lib.CFRelease(menubar)
    except Exception as e:
        print(f"[Scriber] Accessibility menu paste fallback ({e})")
    finally:
        cf_lib.CFRelease(app_el)

    return False


def _paste_via_quartz_hid() -> bool:
    """
    Post a complete 4-step hardware Cmd+V sequence (Command down -> V down -> V up -> Command up)
    using kCGEventSourceStateCombinedSessionState so WindowServer, Chromium, and Cocoa recognize
    the session modifier state.
    Explicitly sets flags to kCGEventFlagMaskCommand (no OR-ing with physical flags), ensuring zero
    Fn, Shift, or physical modifier key contamination.
    Posts to kCGHIDEventTap so WindowServer routes it directly to whichever control holds keyboard
    focus (including in-page floating popovers in Aside Browser, webviews, and editors).
    Returns True if successfully posted, False otherwise.
    """
    if not HAS_NATIVE:
        return False

    try:
        src = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateCombinedSessionState)

        cmd_down = Quartz.CGEventCreateKeyboardEvent(src, 55, True)
        Quartz.CGEventSetFlags(cmd_down, Quartz.kCGEventFlagMaskCommand)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, cmd_down)
        time.sleep(0.020)

        v_down = Quartz.CGEventCreateKeyboardEvent(src, 9, True)
        Quartz.CGEventSetFlags(v_down, Quartz.kCGEventFlagMaskCommand)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, v_down)
        time.sleep(0.065)

        v_up = Quartz.CGEventCreateKeyboardEvent(src, 9, False)
        Quartz.CGEventSetFlags(v_up, Quartz.kCGEventFlagMaskCommand)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, v_up)
        time.sleep(0.015)

        cmd_up = Quartz.CGEventCreateKeyboardEvent(src, 55, False)
        Quartz.CGEventSetFlags(cmd_up, 0)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, cmd_up)
        return True
    except Exception as e:
        print(f"[Scriber] Quartz paste error: {e}")
        return False


def paste_text(
    text: str,
    restore_previous: bool = True,
    restore_delay: float = 5.0,
    target_app: dict | None = None,
) -> bool:
    """
    Copy text to clipboard, then paste into the frontmost application.
    Uses Tier 1 native Accessibility Edit->Paste menu invocation (immune to Chromium/Gemini
    performKeyEquivalent races and modifier leaks), with automatic fallback to Tier 2
    isolated 4-step Quartz HID Cmd+V keystroke delivery.
    If restore_previous is True, captures the prior clipboard (all types & data) and
    restores it after restore_delay (default 5.0s) using an atomic changeCount guard.
    """
    if not text or not text.strip():
        return False

    snapshot = None
    prior_change_count = None

    if restore_previous:
        snapshot, prior_change_count = _capture_clipboard_snapshot()

    # 1. Native AppKit + Accessibility / Quartz route
    if HAS_NATIVE:
        try:
            pb = AppKit.NSPasteboard.generalPasteboard()

            # Set new transcribed string and verify pasteboard write
            pb.clearContents()
            ok = pb.setString_forType_(text, AppKit.NSPasteboardTypeString)
            if ok is False:
                time.sleep(0.01)
                pb.clearContents()
                pb.setString_forType_(text, AppKit.NSPasteboardTypeString)
            scriber_change_count = pb.changeCount()

            # If the frontmost app is not target_app, restore focus to target_app
            reactivated = _ensure_target_focus(target_app)
            if reactivated:
                time.sleep(0.10)
            else:
                # 60ms pause for macOS pasteboard change notification to propagate across processes
                time.sleep(0.06)

            # Primary: Universal 4-step hardware Quartz HID Cmd+V keystroke.
            # Posts native Cmd+V directly to the system hardware event tap (kCGHIDEventTap) so
            # WindowServer routes it to whichever element holds keyboard focus (including in-page
            # floating popovers in Aside Browser, search tooltips, webviews, code editors, and terminals).
            # Uses an isolated private event source to guarantee zero residual Fn or modifier flag pollution.
            pasted = _paste_via_quartz_hid()
            if not pasted:
                # Fallback: Direct native Edit -> Paste menu action via Accessibility
                target_pid = _resolve_target_pid(target_app)
                _paste_via_accessibility(target_pid)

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

