import argparse
import os
import sys
import winreg

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "DeskWidget"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
VBS_PATH = os.path.join(BASE_DIR, "start_widget.vbs")


def get_autostart_command() -> str:
    return f'wscript.exe //B "{VBS_PATH}"'


def is_autostart_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, VALUE_NAME)
            return bool(val)
    except FileNotFoundError:
        return False
    except OSError:
        return False


def set_autostart(enabled: bool) -> bool:
    if enabled:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, get_autostart_command())
        return True
    else:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, VALUE_NAME)
        except FileNotFoundError:
            pass
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description="Center Console 開機自動啟動管理")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--enable", action="store_true", help="啟用開機自動啟動")
    group.add_argument("--disable", action="store_true", help="停用開機自動啟動")
    group.add_argument("--toggle", action="store_true", help="切換開機自動啟動狀態")
    group.add_argument("--status", action="store_true", help="顯示目前狀態")
    args = parser.parse_args()

    if args.enable:
        state = set_autostart(True)
    elif args.disable:
        state = set_autostart(False)
    elif args.toggle:
        state = set_autostart(not is_autostart_enabled())
    else:
        state = is_autostart_enabled()

    print(f"Center Console 開機自動啟動：{'已啟用' if state else '已停用'}")
    if state:
        print(f"登錄檔命令：{get_autostart_command()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
