"""Processo com prazo que, no prazo, morre com toda a árvore: o git e os auxiliares que ele abriu.

O `git` roda `git-remote-https`, `sh` e ganchos como processos filhos. Matar só o `git` deixava os filhos vivos, com a
credencial no ambiente e o diretório de trabalho preso. No Windows a árvore vai num Job Object; no POSIX, num grupo de
processos próprio.
"""

from __future__ import annotations

import os
import signal
import subprocess
import time
from collections.abc import Sequence
from typing import Any

_ESPERA_FIM_S = 10


def rodar_com_prazo(argv: Sequence[str], prazo_s: float, **kw: Any) -> int | None:
    """O código de saída, ou `None` quando o prazo acabou e a árvore inteira já terminou."""
    if os.name == "nt":
        return _no_windows(argv, prazo_s, **kw)
    processo = subprocess.Popen(argv, start_new_session=True, **kw)
    try:
        return processo.wait(prazo_s)
    except subprocess.TimeoutExpired:
        os.killpg(processo.pid, signal.SIGKILL)
        processo.wait()
        return None


def _no_windows(argv: Sequence[str], prazo_s: float, **kw: Any) -> int | None:
    import ctypes
    from ctypes import wintypes

    class Contabilidade(ctypes.Structure):  # JOBOBJECT_BASIC_ACCOUNTING_INFORMATION
        _fields_ = [
            ("tempos", ctypes.c_int64 * 4),
            ("falhas_de_pagina", wintypes.DWORD),
            ("processos", wintypes.DWORD),
            ("ativos", wintypes.DWORD),
            ("encerrados", wintypes.DWORD),
        ]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.CreateJobObjectW.argtypes = (wintypes.LPVOID, wintypes.LPCWSTR)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    k32.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
    k32.QueryInformationJobObject.argtypes = (
        wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, wintypes.LPDWORD,
    )  # fmt: skip
    k32.CloseHandle.argtypes = (wintypes.HANDLE,)
    ntdll = ctypes.WinDLL("ntdll")
    ntdll.NtResumeProcess.argtypes = (wintypes.HANDLE,)

    job = k32.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        # Suspenso até entrar no job: nenhum filho nasce fora dele.
        processo = subprocess.Popen(argv, creationflags=0x4, **kw)  # CREATE_SUSPENDED
        alca = k32.OpenProcess(
            0x0100 | 0x0001 | 0x0800, False, processo.pid
        )  # SET_QUOTA, TERMINATE, SUSPEND_RESUME
        try:
            if not alca or not k32.AssignProcessToJobObject(job, alca):
                erro = ctypes.WinError(ctypes.get_last_error())
                processo.kill()
                processo.wait()
                raise erro
            ntdll.NtResumeProcess(alca)
        finally:
            if alca:
                k32.CloseHandle(alca)
        try:
            return processo.wait(prazo_s)
        except subprocess.TimeoutExpired:
            k32.TerminateJobObject(job, 1)
            processo.wait()
            conta, limite = Contabilidade(), time.monotonic() + _ESPERA_FIM_S
            while (
                k32.QueryInformationJobObject(job, 1, ctypes.byref(conta), ctypes.sizeof(conta), None)
                and conta.ativos
                and time.monotonic() < limite
            ):
                time.sleep(0.05)
            return None
    finally:
        k32.CloseHandle(job)
