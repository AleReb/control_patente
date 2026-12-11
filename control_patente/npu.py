# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 Centro C+ - Universidad del Desarrollo y autores (ver AUTHORS.md)
"""Acceso mínimo a la NPU VIP9000 (Allwinner A733) vía VIPLite (libNBGlinker.so), con ctypes.

Carga un modelo compilado .nb, recibe la entrada ya cuantizada (bytes) y devuelve las salidas
como arreglos float32 (descuantizadas).
"""
import ctypes as C

import numpy as np

_FMT = {0: np.float32, 1: np.float16, 2: np.uint8, 3: np.int8, 4: np.uint16, 5: np.int16,
        8: np.int32, 9: np.uint32}
PROP_INPUT_COUNT, PROP_OUTPUT_COUNT = 1, 2
BP_QUANT, BP_NDIM, BP_DIMS, BP_FMT, BP_FIXPOS, BP_SCALE, BP_ZP = 0, 1, 2, 3, 4, 5, 6
FLUSH, INVALIDATE = 1, 2

class _Params(C.Structure):
    class _Q(C.Union):
        class _Aff(C.Structure):
            _fields_ = [("scale", C.c_float), ("zero_point", C.c_int32)]
        _fields_ = [("fixed_point_pos", C.c_int32), ("affine", _Aff)]
    _fields_ = [("num_of_dims", C.c_uint32), ("sizes", C.c_uint32 * 6), ("data_format", C.c_int32),
                ("quant_format", C.c_int32), ("quant", _Q), ("memory_type", C.c_uint32)]

class Tensor:
    def __init__(self, lib, net, idx, es_entrada):
        q = lib.vip_query_input if es_entrada else lib.vip_query_output
        u = C.c_uint32()
        q(net, idx, BP_NDIM, C.byref(u)); nd = u.value
        dims = (C.c_uint32 * 6)()
        q(net, idx, BP_DIMS, dims)
        q(net, idx, BP_FMT, C.byref(u)); self.fmt = u.value
        q(net, idx, BP_QUANT, C.byref(u)); self.quant = u.value
        f = C.c_float(); z = C.c_uint32(); p = C.c_uint8()
        q(net, idx, BP_SCALE, C.byref(f)); q(net, idx, BP_ZP, C.byref(z)); q(net, idx, BP_FIXPOS, C.byref(p))
        self.scale, self.zp, self.fixpos = f.value, z.value, p.value
        self.dims = list(dims[:nd])  # orden VIP: el más interno primero (W,H,C,N)
        self.dtype = _FMT[self.fmt]
        prm = _Params(num_of_dims=nd, data_format=self.fmt, quant_format=self.quant)
        for i in range(nd):
            prm.sizes[i] = self.dims[i]
        if self.quant == 2:
            prm.quant.affine.scale, prm.quant.affine.zero_point = self.scale, self.zp
        elif self.quant == 1:
            prm.quant.fixed_point_pos = self.fixpos
        self.buf = C.c_void_p()
        st = lib.vip_create_buffer(C.byref(prm), C.sizeof(prm), C.byref(self.buf))
        if st:
            raise RuntimeError(f"vip_create_buffer={st}")
        self.size = lib.vip_get_buffer_size(self.buf)
        self.ptr = lib.vip_map_buffer(self.buf)
        self.n = int(np.prod(self.dims))

    def a_float(self, raw):
        x = raw.astype(np.float32)
        if self.quant == 2:
            return (x - self.zp) * self.scale
        if self.quant == 1:
            return x / (2.0 ** self.fixpos) if self.fixpos < 128 else x * (2.0 ** (256 - self.fixpos))
        return x

    def __repr__(self):
        return f"dims={self.dims} fmt={self.dtype.__name__} quant={self.quant} scale={self.scale:.5f} zp={self.zp}"

class RedNPU:
    _init = False

    def __init__(self, ruta_nb, lib="libNBGlinker.so"):
        L = self.lib = C.CDLL(lib)
        for fn, res in [("vip_init", C.c_int), ("vip_create_network", C.c_int), ("vip_prepare_network", C.c_int),
                        ("vip_query_network", C.c_int), ("vip_query_input", C.c_int), ("vip_query_output", C.c_int),
                        ("vip_create_buffer", C.c_int), ("vip_map_buffer", C.c_void_p),
                        ("vip_get_buffer_size", C.c_uint32), ("vip_flush_buffer", C.c_int),
                        ("vip_set_input", C.c_int), ("vip_set_output", C.c_int), ("vip_run_network", C.c_int)]:
            getattr(L, fn).restype = res
        L.vip_create_network.argtypes = [C.c_char_p, C.c_uint32, C.c_int, C.POINTER(C.c_void_p)]
        L.vip_query_input.argtypes = L.vip_query_output.argtypes = [C.c_void_p, C.c_uint32, C.c_int, C.c_void_p]
        L.vip_query_network.argtypes = [C.c_void_p, C.c_int, C.c_void_p]
        L.vip_create_buffer.argtypes = [C.c_void_p, C.c_uint32, C.POINTER(C.c_void_p)]
        L.vip_map_buffer.argtypes = L.vip_get_buffer_size.argtypes = [C.c_void_p]
        L.vip_flush_buffer.argtypes = [C.c_void_p, C.c_int]
        L.vip_set_input.argtypes = L.vip_set_output.argtypes = [C.c_void_p, C.c_uint32, C.c_void_p]
        L.vip_prepare_network.argtypes = L.vip_run_network.argtypes = [C.c_void_p]
        if not RedNPU._init:
            st = L.vip_init()
            if st:
                raise RuntimeError(f"vip_init={st}")
            RedNPU._init = True
        self.net = C.c_void_p()
        st = L.vip_create_network(ruta_nb.encode(), 0, 1, C.byref(self.net))
        if st:
            raise RuntimeError(f"vip_create_network={st}")
        u = C.c_uint32()
        L.vip_query_network(self.net, PROP_INPUT_COUNT, C.byref(u)); ni = u.value
        L.vip_query_network(self.net, PROP_OUTPUT_COUNT, C.byref(u)); no = u.value
        self.entradas = [Tensor(L, self.net, i, True) for i in range(ni)]
        self.salidas = [Tensor(L, self.net, i, False) for i in range(no)]
        st = L.vip_prepare_network(self.net)
        if st:
            raise RuntimeError(f"vip_prepare_network={st}")
        for i, t in enumerate(self.entradas):
            L.vip_set_input(self.net, i, t.buf)
        for i, t in enumerate(self.salidas):
            L.vip_set_output(self.net, i, t.buf)

    def ejecutar(self, *datos):
        """datos: arreglos ya en el tipo y orden de memoria de cada entrada."""
        L = self.lib
        for t, d in zip(self.entradas, datos):
            d = np.ascontiguousarray(d, dtype=t.dtype)
            C.memmove(t.ptr, d.ctypes.data, d.nbytes)
            L.vip_flush_buffer(t.buf, FLUSH)
        st = L.vip_run_network(self.net)
        if st:
            raise RuntimeError(f"vip_run_network={st}")
        out = []
        for t in self.salidas:
            L.vip_flush_buffer(t.buf, INVALIDATE)
            raw = np.ctypeslib.as_array(C.cast(t.ptr, C.POINTER(np.ctypeslib.as_ctypes_type(t.dtype))), shape=(t.n,))
            # Vista directa sobre la memoria de la NPU (sin copia) si ya es float32; válida hasta la próxima ejecución.
            out.append((raw if t.dtype == np.float32 and t.quant == 0 else t.a_float(raw)).reshape(t.dims[::-1]))
        return out
