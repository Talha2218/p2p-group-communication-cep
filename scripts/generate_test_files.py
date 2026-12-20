"""Generate unique, deterministic test files for every peer.

    python scripts/generate_test_files.py                 # A-D, 2 files of 2 MiB each
    python scripts/generate_test_files.py --peers A B C D E --size-mib 2 --count 2

Files go to runtime/<peer>/shared/<peer>_file<k>_<size>MB.bin. Content is
produced by SHA-256 in counter mode from the file name, so the same command
always yields byte-identical files (reproducible) and no two files are equal.
"""

import argparse
import hashlib
import os


def make_file(path: str, size: int, label: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    digest = hashlib.sha256()
    with open(path, "wb") as out:
        counter = 0
        written = 0
        while written < size:
            block = b"".join(hashlib.sha256(f"{label}:{counter + i}".encode()).digest() for i in range(2048))
            counter += 2048
            block = block[:size - written]
            out.write(block)
            digest.update(block)
            written += len(block)
    return digest.hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--peers", nargs="+", default=["A", "B", "C", "D"])
    parser.add_argument("--count", type=int, default=2)
    parser.add_argument("--size-mib", type=float, default=2)
    parser.add_argument("--runtime", default="runtime")
    args = parser.parse_args()
    size = int(args.size_mib * 1024 * 1024)
    label_size = f"{args.size_mib:g}MB"
    for peer in args.peers:
        for k in range(1, args.count + 1):
            name = f"{peer}_file{k}_{label_size}.bin"
            path = os.path.join(args.runtime, peer, "shared", name)
            sha = make_file(path, size, name)
            print(f"{path}  {size} bytes  sha256={sha[:16]}...")


if __name__ == "__main__":
    main()
