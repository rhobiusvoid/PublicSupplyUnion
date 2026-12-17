import os
import sys


def _message(text):
    """a Windows message box (the release starts without a console, so print() would show nothing)"""
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "PMU balance suite", 0x10)
    except Exception:
        pass


if "--balance" in sys.argv[1:]:  # the balance suite works from the server's master: fetch it before the workspace loads
    from psu import config as _config
    windowless = sys.stdout is None or sys.stderr is None
    _logpath = os.path.join(_config.cache_dir(), "balance_suite.log")
    if windowless:  # pythonw: keep what would have been printed
        sys.stdout = sys.stderr = open(_logpath, "w", encoding="utf-8", buffering=1)
    # the release folder may carry server.txt (the server's address) for players without the PMU launcher's ini
    _txt = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(sys.executable))), "server.txt")
    if not os.environ.get("PSU_SERVER") and os.path.isfile(_txt) and _config.server_address() is None:
        with open(_txt, encoding="utf-8") as f:
            _addr = f.read().strip()
        if _addr:
            os.environ["PSU_SERVER"] = _addr
    from .balance import prepare
    try:
        os.environ["PSU_BALANCE_STATUS"] = prepare()
    except FileNotFoundError as err:
        print(err)
        if windowless:
            _message(str(err))
        sys.exit(1)
    try:
        from .app import main
        code = main()
    except Exception:
        import traceback
        traceback.print_exc()
        code = 1
    if code and windowless:
        _message("The balance suite stopped with an error. Details are in\n" + _logpath)
    sys.exit(code)

from .app import main  # noqa: E402

sys.exit(main())
