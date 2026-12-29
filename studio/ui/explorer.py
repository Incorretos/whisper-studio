"""Select a file in Windows Explorer from a background worker."""
import ctypes


def select_file(path):
    # OleDLL raises OSError for failed HRESULTs. Each worker initializes COM
    # for the duration of the request, independently of the Qt GUI thread.
    com = ctypes.OleDLL("ole32")
    shell = ctypes.OleDLL("shell32")
    pidl = ctypes.c_void_p()
    com.CoInitialize(None)
    try:
        shell.SHParseDisplayName(str(path.absolute()), None, ctypes.byref(pidl), 0, None)
        try:
            # With zero children the absolute PIDL identifies the file itself.
            shell.SHOpenFolderAndSelectItems(pidl, 0, None, 0)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(pidl)
    finally:
        ctypes.windll.ole32.CoUninitialize()
