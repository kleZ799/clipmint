"""How many video encoders an NVIDIA card has, asked of its driver.

nvidia-smi and ffmpeg don't say. The encode API does, but only to a session, so
this opens one, asks, and closes it. The numbers here are from nvEncodeAPI.h.
"""
from __future__ import annotations

import ctypes
import os

_VERSION = 12 | (1 << 24)       # API 12.1: drivers from early 2023 on
_CUDA_DEVICE = 1
_NUM_ENCODER_ENGINES = 49
# Where each function is in the list the driver fills in.
_GET_CAPS, _DESTROY, _OPEN = 7, 27, 29


def _struct(version: int) -> int:
    return _VERSION | (version << 16) | (7 << 28)


class _Codec(ctypes.Structure):
    _fields_ = [("a", ctypes.c_uint32), ("b", ctypes.c_uint16), ("c", ctypes.c_uint16),
                ("d", ctypes.c_ubyte * 8)]


_H264 = _Codec(0x6BC82762, 0x4E63, 0x4CA4,
               (ctypes.c_ubyte * 8)(0xAA, 0x85, 0x1E, 0x50, 0xF3, 0x21, 0xF6, 0xBF))


class _Functions(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("reserved", ctypes.c_uint32),
                ("at", ctypes.c_void_p * 320)]


class _Session(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("device_type", ctypes.c_uint32),
                ("device", ctypes.c_void_p), ("reserved", ctypes.c_void_p),
                ("api_version", ctypes.c_uint32), ("reserved1", ctypes.c_uint32 * 253),
                ("reserved2", ctypes.c_void_p * 64)]


class _Question(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint32), ("capability", ctypes.c_uint32),
                ("reserved", ctypes.c_uint32 * 62)]


def _ok(status: int, what: str) -> None:
    if status:
        raise OSError(f"{what} answered {status}")


def _ask() -> int:
    if os.name == "nt":
        cuda, api = ctypes.WinDLL("nvcuda.dll"), ctypes.WinDLL("nvEncodeAPI64.dll")
    else:
        cuda, api = ctypes.CDLL("libcuda.so.1"), ctypes.CDLL("libnvidia-encode.so.1")
    call = ctypes.CFUNCTYPE

    functions = _Functions(version=_struct(2))
    _ok(api.NvEncodeAPICreateInstance(ctypes.byref(functions)), "the encode API")
    _ok(cuda.cuInit(0), "cuInit")
    device, context = ctypes.c_int(), ctypes.c_void_p()
    _ok(cuda.cuDeviceGet(ctypes.byref(device), 0), "cuDeviceGet")
    _ok(cuda.cuCtxCreate_v2(ctypes.byref(context), 0, device), "cuCtxCreate")
    try:
        session = _Session(version=_struct(1), device_type=_CUDA_DEVICE,
                           device=context, api_version=_VERSION)
        encoder, count = ctypes.c_void_p(), ctypes.c_int()
        opened = call(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)(
            functions.at[_OPEN])(ctypes.byref(session), ctypes.byref(encoder))
        try:
            _ok(opened, "opening a session")
            question = _Question(version=_struct(1), capability=_NUM_ENCODER_ENGINES)
            _ok(call(ctypes.c_int, ctypes.c_void_p, _Codec, ctypes.c_void_p,
                     ctypes.c_void_p)(functions.at[_GET_CAPS])(
                encoder, _H264, ctypes.byref(question), ctypes.byref(count)), "the question")
        finally:
            if encoder:
                call(ctypes.c_int, ctypes.c_void_p)(functions.at[_DESTROY])(encoder)
    finally:
        cuda.cuCtxDestroy_v2(context)
    return count.value


def encoders() -> int:
    """One when the driver is too old to say, or there is no NVIDIA card."""
    try:
        return max(1, min(8, _ask()))
    except (OSError, AttributeError) as e:
        print(f"[accel] could not count the video encoders ({e}) - using one", flush=True)
        return 1
