"""Proteção da chave do Gemini no perfil Windows que executa o servidor."""

import ctypes
import sys
from ctypes import wintypes


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def transform(secret, protect):
    if sys.platform != "win32":
        raise OSError("A proteção da chave exige Windows.")
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    call = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    call.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                     ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
    call.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = ctypes.create_string_buffer(secret)
    source = Blob(len(secret), ctypes.addressof(buffer))
    destination = Blob()
    try:
        if not call(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(destination)):
            raise ctypes.WinError(ctypes.get_last_error())
        return ctypes.string_at(destination.data, destination.size)
    finally:
        ctypes.memset(ctypes.addressof(buffer), 0, len(secret))
        if destination.data:
            ctypes.memset(destination.data, 0, destination.size)
            kernel.LocalFree(destination.data)


def encrypt(key):
    return transform(key.encode("utf-8"), protect=True)


def decrypt(blob):
    return transform(blob, protect=False).decode("utf-8")
