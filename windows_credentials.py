import ctypes
from ctypes import wintypes


class Credential(ctypes.Structure):
    _fields_ = [
        ('Flags', wintypes.DWORD), ('Type', wintypes.DWORD), ('TargetName', wintypes.LPWSTR),
        ('Comment', wintypes.LPWSTR), ('LastWritten', wintypes.FILETIME),
        ('CredentialBlobSize', wintypes.DWORD), ('CredentialBlob', ctypes.POINTER(ctypes.c_ubyte)),
        ('Persist', wintypes.DWORD), ('AttributeCount', wintypes.DWORD), ('Attributes', ctypes.c_void_p),
        ('TargetAlias', wintypes.LPWSTR), ('UserName', wintypes.LPWSTR),
    ]


class WindowsCredential:
    GENERIC = 1
    LOCAL_MACHINE = 2
    NOT_FOUND = 1168

    def __init__(self, target='HexNote.OpenAI'):
        self.target = target
        self.api = ctypes.WinDLL('advapi32', use_last_error=True)
        self.api.CredReadW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                       ctypes.POINTER(ctypes.POINTER(Credential)))
        self.api.CredWriteW.argtypes = (ctypes.POINTER(Credential), wintypes.DWORD)
        self.api.CredDeleteW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD)
        self.api.CredFree.argtypes = (ctypes.c_void_p,)
        self.api.CredFree.restype = None

    def load(self):
        address = ctypes.POINTER(Credential)()
        if not self.api.CredReadW(self.target, self.GENERIC, 0, ctypes.byref(address)):
            error = ctypes.get_last_error()
            if error == self.NOT_FOUND:
                return ''
            raise ctypes.WinError(error)
        try:
            credential = address.contents
            return ctypes.string_at(credential.CredentialBlob, credential.CredentialBlobSize).decode('utf-8')
        finally:
            self.api.CredFree(address)

    def save(self, key):
        raw = key.encode('utf-8')
        blob = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        credential = Credential(Type=self.GENERIC, TargetName=self.target, CredentialBlobSize=len(raw),
                                CredentialBlob=blob, Persist=self.LOCAL_MACHINE,
                                UserName='HexNote' if self.target=='HexNote.Vault.v1' else 'OpenAI API')
        if not self.api.CredWriteW(ctypes.byref(credential), 0):
            raise ctypes.WinError(ctypes.get_last_error())

    def remove(self):
        if not self.api.CredDeleteW(self.target, self.GENERIC, 0):
            error = ctypes.get_last_error()
            if error != self.NOT_FOUND:
                raise ctypes.WinError(error)
