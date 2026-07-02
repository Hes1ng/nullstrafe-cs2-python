import ctypes
import ctypes.wintypes as wintypes
import time

MODE = 'last_input_wins'

VK_A, VK_D, VK_W, VK_S = 0x41, 0x44, 0x57, 0x53
SCAN_A, SCAN_D, SCAN_W, SCAN_S = 0x1E, 0x20, 0x11, 0x1F

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
LLKHF_INJECTED = 0x00000010

KEYEVENTF_SCANCODE = 0x0008
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

ULONG_PTR = ctypes.c_size_t
LRESULT = ctypes.c_ssize_t
HHOOK = ctypes.c_void_p


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", ctypes.c_long),
        ("dy", ctypes.c_long),
        ("mouseData", ctypes.c_ulong),
        ("dwFlags", ctypes.c_ulong),
        ("time", ctypes.c_ulong),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", ctypes.c_ulong),
        ("wParamL", ctypes.c_short),
        ("wParamH", ctypes.c_ushort),
    ]


class INPUT_union(ctypes.Union):
    _fields_ = [
        ("ki", KEYBDINPUT),
        ("mi", MOUSEINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", ctypes.c_ulong),
        ("union", INPUT_union),
    ]


def send_scan(scan_code, key_up):
    flags = KEYEVENTF_SCANCODE
    if key_up:
        flags |= KEYEVENTF_KEYUP
    inp = INPUT(
        type=INPUT_KEYBOARD,
        union=INPUT_union(ki=KEYBDINPUT(0, scan_code, flags, 0, 0))
    )
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))


class AxisSOCD:
    def __init__(self, scan_neg, scan_pos, vk_neg, vk_pos, label_neg, label_pos):
        self.scan_neg = scan_neg
        self.scan_pos = scan_pos
        self.vk_neg = vk_neg
        self.vk_pos = vk_pos
        self.label_neg = label_neg
        self.label_pos = label_pos

        self.neg_held = False
        self.pos_held = False
        self.last_pressed = None
        self.current_output = None

    def set_output(self, direction):
        if self.current_output == direction:
            return

        if self.current_output == self.label_neg:
            send_scan(self.scan_neg, True)
        elif self.current_output == self.label_pos:
            send_scan(self.scan_pos, True)

        if direction == self.label_neg:
            send_scan(self.scan_neg, False)
        elif direction == self.label_pos:
            send_scan(self.scan_pos, False)

        self.current_output = direction

    def recompute(self):
        if self.neg_held and self.pos_held:
            if MODE == 'last_input_wins':
                direction = self.label_neg if self.last_pressed == self.vk_neg else self.label_pos
            else:
                direction = None
            self.set_output(direction)
        elif self.neg_held:
            self.set_output(self.label_neg)
        elif self.pos_held:
            self.set_output(self.label_pos)
        else:
            self.set_output(None)

    def handle(self, vk, down):
        if vk == self.vk_neg:
            if down:
                if not self.neg_held:
                    self.neg_held = True
                    self.last_pressed = self.vk_neg
                    self.recompute()
            else:
                self.neg_held = False
                self.recompute()
            return True
        if vk == self.vk_pos:
            if down:
                if not self.pos_held:
                    self.pos_held = True
                    self.last_pressed = self.vk_pos
                    self.recompute()
            else:
                self.pos_held = False
                self.recompute()
            return True
        return False

    def release_all(self):
        self.set_output(None)


horizontal = AxisSOCD(SCAN_A, SCAN_D, VK_A, VK_D, 'left', 'right')
vertical = AxisSOCD(SCAN_W, SCAN_S, VK_W, VK_S, 'up', 'down')

WATCHED_VKS = {VK_A, VK_D, VK_W, VK_S}

LowLevelKeyboardProc = ctypes.WINFUNCTYPE(
    LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
)

user32.SetWindowsHookExW.restype = HHOOK
user32.SetWindowsHookExW.argtypes = [
    ctypes.c_int, LowLevelKeyboardProc, wintypes.HINSTANCE, wintypes.DWORD
]
user32.CallNextHookEx.restype = LRESULT
user32.CallNextHookEx.argtypes = [
    HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM
]
user32.UnhookWindowsHookEx.argtypes = [HHOOK]


def hook_callback(nCode, wParam, lParam):
    if nCode == 0:
        kb = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
        injected = bool(kb.flags & LLKHF_INJECTED)
        vk = kb.vkCode

        if not injected and vk in WATCHED_VKS:
            down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
            handled = horizontal.handle(vk, down)
            if not handled:
                vertical.handle(vk, down)
            return 1

    return user32.CallNextHookEx(None, nCode, wParam, lParam)


def main():
    pointer = LowLevelKeyboardProc(hook_callback)
    hook_id = user32.SetWindowsHookExW(WH_KEYBOARD_LL, pointer, None, 0)

    if not hook_id:
        err = ctypes.GetLastError()
        print(f"SetWindowsHookExW failed, error code: {err}")
        return

    msg = wintypes.MSG()
    try:
        while True:
            res = user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1)
            if res:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            time.sleep(0.001)
    except KeyboardInterrupt:
        horizontal.release_all()
        vertical.release_all()
    finally:
        user32.UnhookWindowsHookEx(hook_id)


if __name__ == "__main__":
    main()