#!/usr/bin/env python3
"""Where a GGUF's bytes are: its tensors by family and the largest of them, from the header alone.

    layout.py FILE.gguf ...

The header is read through a mapping of the file: no weights are read, no model is loaded and
nothing runs on the GPU. A tensor's size is the distance to the next tensor's offset, so it
includes the padding to the file's alignment (under 32 bytes a tensor). blk.N.x is summed over
N as blk.*.x. Which of the families are lookup tables (GET_ROWS) and which are products is in
llama-arch.cpp, not in the file. No verdict (DOSSIER.md section 4.167).
"""
import mmap
import re
import struct
import sys

MIB = 1 << 20
FAMILIES = 12
LARGEST = 6
SCALARS = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}
STRING, ARRAY = 8, 9
TYPES = {0: "F32", 1: "F16", 2: "Q4_0", 3: "Q4_1", 6: "Q5_0", 7: "Q5_1", 8: "Q8_0", 9: "Q8_1", 10: "Q2_K",
         11: "Q3_K", 12: "Q4_K", 13: "Q5_K", 14: "Q6_K", 15: "Q8_K", 16: "IQ2_XXS", 17: "IQ2_XS", 18: "IQ3_XXS",
         19: "IQ1_S", 20: "IQ4_NL", 21: "IQ3_S", 22: "IQ2_S", 23: "IQ4_XS", 24: "I8", 25: "I16", 26: "I32",
         27: "I64", 28: "F64", 29: "IQ1_M", 30: "BF16"}
SHOWN = ("block_count", "context_length", "embedding_length", "embedding_length_per_layer_input",
         "attention.sliding_window", "attention.shared_kv_layers", "full_attention_interval",
         "nextn_predict_layers")


class Header:
    def __init__(self, data):
        self.data = data
        self.at = 0

    def scalar(self, fmt):
        value, = struct.unpack_from(fmt, self.data, self.at)
        self.at += struct.calcsize(fmt)
        return value

    def string(self):
        end = self.at + 8 + struct.unpack_from("<Q", self.data, self.at)[0]
        text = self.data[self.at + 8:end].decode("utf-8", "replace")
        self.at = end
        return text

    def value(self, kind):
        """A scalar or a string; an array (the vocabulary) is passed over and read as None."""
        if kind == STRING:
            return self.string()
        if kind != ARRAY:
            return self.scalar(SCALARS[kind])
        kind = self.scalar("<I")
        count = self.scalar("<Q")
        if kind in SCALARS:
            self.at += count * struct.calcsize(SCALARS[kind])
        elif kind == STRING:
            for _ in range(count):
                self.at += 8 + struct.unpack_from("<Q", self.data, self.at)[0]
        else:
            for _ in range(count):
                self.value(kind)
        return None


def layout(path):
    """The file's scalar metadata, and (bytes, name, type, dims) for every tensor."""
    with open(path, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
        if data[:4] != b"GGUF":
            raise ValueError(f"{path}: not a GGUF file")
        header = Header(data)
        header.at = 8  # the magic and the version
        n_tensors = header.scalar("<Q")
        n_kv = header.scalar("<Q")
        kv = {}
        for _ in range(n_kv):
            key = header.string()
            kv[key] = header.value(header.scalar("<I"))
        tensors = []
        for _ in range(n_tensors):
            name = header.string()
            dims = [header.scalar("<Q") for _ in range(header.scalar("<I"))]
            kind = header.scalar("<I")
            tensors.append((header.scalar("<Q"), name, kind, dims))
        align = kv.get("general.alignment") or 32
        payload = len(data) - -(-header.at // align) * align
    tensors.sort()
    ends = [offset for offset, _, _, _ in tensors[1:]] + [payload]
    return kv, [(end - offset, name, kind, dims) for (offset, name, kind, dims), end in zip(tensors, ends)]


def report(path):
    kv, tensors = layout(path)
    arch = kv.get("general.architecture", "?")
    total = sum(size for size, _, _, _ in tensors)
    print(f"{path}: {arch}, {kv.get('general.size_label', '?')}, {len(tensors)} tensors, {total / MIB:.1f} MiB")
    print("  " + ", ".join(f"{key} {kv[f'{arch}.{key}']}" for key in SHOWN if f"{arch}.{key}" in kv))
    families = {}
    for size, name, _, _ in tensors:
        family = re.sub(r"^blk\.\d+\.", "blk.*.", name)
        families[family] = families.get(family, 0) + size
    for family, size in sorted(families.items(), key=lambda item: -item[1])[:FAMILIES]:
        print(f"  {size / MIB:9.1f} MiB  {family}")
    print("  largest:")
    for size, name, kind, dims in sorted(tensors, reverse=True)[:LARGEST]:
        print(f"  {size / MIB:9.1f} MiB  {name}  {TYPES.get(kind, kind)}  {' x '.join(map(str, dims))}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for model in sys.argv[1:]:
        report(model)
