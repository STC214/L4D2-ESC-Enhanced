"""Check actual child-control positions before and after resizing the portable EXE."""

import argparse
import ctypes as c
from ctypes import wintypes as w
import json
from pathlib import Path
import subprocess

from c_session_release import save
from package_portable_refresh import EXE, sha
from review_studio_ui import dlg, find, native, post, wait_for

get_window_rect = native('GetWindowRect', w.BOOL, w.HWND, c.POINTER(w.RECT))
get_client_rect = native('GetClientRect', w.BOOL, w.HWND, c.POINTER(w.RECT))
client_to_screen = native('ClientToScreen', w.BOOL, w.HWND, c.POINTER(w.POINT))
set_position = native('SetWindowPos', w.BOOL, w.HWND, w.HWND, c.c_int, c.c_int, c.c_int, c.c_int, w.UINT)
window_visible = native('IsWindowVisible', w.BOOL, w.HWND)
is_iconic = native('IsIconic', w.BOOL, w.HWND)
show = native('ShowWindowAsync', w.BOOL, w.HWND, c.c_int)
get_dpi = native('GetDpiForWindow', w.UINT, w.HWND)

# Explicit expected rows, independent of the Go layout function.
ROWS = ((101, 106), (107,), (102, 103), (109,), (105, 108), (104, 113))
DEFAULT = (1040, 680)
DEFAULT_ROWS = (218, 249, 356, 387, 494, 525)


def bounds(call, hwnd):
    result = w.RECT()
    assert hwnd and call(hwnd, c.byref(result))
    return result.right - result.left, result.bottom - result.top


def assert_layout(hwnd, scenario, client, rows):
    size = bounds(get_client_rect, hwnd)
    assert size == client, (scenario, 'client', size, client)
    origin = w.POINT()
    assert client_to_screen(hwnd, c.byref(origin))
    expected, actual = {}, {}
    for row, y in zip(ROWS, rows, strict=True):
        for column, control in enumerate(row):
            position = w.RECT()
            child = dlg(hwnd, control)
            assert child and get_window_rect(child, c.byref(position))
            expected[str(control)] = [client[0] - 378 + column * 179, y, 171 if len(row) == 2 else 350, 28]
            actual[str(control)] = [position.left - origin.x, position.top - origin.y,
                                    position.right - position.left, position.bottom - position.top]
    assert actual == expected, (scenario, actual, expected)
    return {'scenario': scenario, 'client': list(size), 'expected': expected, 'actual': actual}


def observe(folder, baseline):
    # The prior native smoke run created a disposable game root/settings here.
    settings = json.loads((folder / 'CSP_Spray_Data/settings.json').read_text(encoding='utf-8'))
    game = Path(settings['GameDirectory'])
    assert game.resolve(strict=True) == (folder / 'game-path-fixture').resolve(strict=True)
    command = [str(folder / EXE)]
    checks = []
    with subprocess.Popen(command, cwd=folder) as proc:
        try:
            hwnd = wait_for(lambda: (found if (found := find(proc.pid, 'CSPSprayManagerWin32'))
                                     and window_visible(found) and dlg(found, 113) else None), 'visible studio')
            assert get_dpi(hwnd) == 96, 'Native pixel checks require a 96-DPI desktop fixture'
            outer_w, outer_h = bounds(get_window_rect, hwnd)
            client_w, client_h = bounds(get_client_rect, hwnd)
            dx, dy = outer_w - client_w, outer_h - client_h

            def resize(label, request, expected, rows):
                width, height = request
                assert set_position(hwnd, None, 0, 0, width + dx, height + dy, 0x16)
                checks.append(assert_layout(hwnd, label, expected, rows) | {'requested_client': list(request)})

            if baseline:
                checks.append(assert_layout(hwnd, 'v1.15.8 default', DEFAULT, (200, 231, 294, 325, 388, 419)))
            else:
                checks.append(assert_layout(hwnd, 'default', DEFAULT, DEFAULT_ROWS))
                resize('smaller', (904, 611), (904, 611), (206, 237, 321, 352, 436, 467))
                resize('minimum', (820, 560), (820, 560), (198, 229, 296, 327, 394, 425))
                resize('attempt smaller than minimum', (760, 500), (820, 560), (198, 229, 296, 327, 394, 425))
                resize('odd dimensions', (1041, 681), (1041, 681), DEFAULT_ROWS)
                resize('enlarged', (1140, 790), (1140, 790), (236, 267, 410, 441, 585, 616))
                resize('return to default', DEFAULT, DEFAULT, DEFAULT_ROWS)
                assert show(hwnd, 6)  # SW_MINIMIZE
                wait_for(lambda: is_iconic(hwnd), 'minimize')
                assert show(hwnd, 9)  # SW_RESTORE
                wait_for(lambda: not is_iconic(hwnd), 'restore')
                checks.append(assert_layout(hwnd, 'minimize and restore', DEFAULT, DEFAULT_ROWS))
            assert post(hwnd, 0x10, 0, 0)
            code = proc.wait(timeout=10)
            assert code == 0
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)
    return {'command': command, 'cwd': str(folder), 'exit_status': code,
            'exe_sha256': sha((folder / EXE).read_bytes()), 'scenarios': checks}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('baseline', 'candidate', 'report'):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    old = observe(args.baseline.resolve(strict=True), baseline=True)
    new = observe(args.candidate.resolve(strict=True), baseline=False)
    save(args.report, {'status': 'PASS', 'baseline': old, 'candidate': new, 'native_dpi': 96})
    print(f'PASS {len(new["scenarios"])} native layout scenarios against the previous executable')
