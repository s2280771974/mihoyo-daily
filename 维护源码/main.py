"""Windows entry point. A scheduled run does not import the GUI stack."""
import ctypes
import sys

from daily import Store, auto_run


def alert(message):
    # A scheduled task must also exit when there is nobody at the keyboard.
    ctypes.windll.user32.MessageBoxTimeoutW(
        None, message, "米游社签到助手", 0x30, 0, 60000
    )


def main():
    store = Store()
    if sys.argv[1:] == ["--auto"]:
        return auto_run(store, alert)
    if sys.argv[1:]:
        return 2
    from window import launch
    return launch(store)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        alert("程序未能正常启动，请确认应用文件完整，并使用当前 Windows 账户重试。")
        sys.exit(1)
