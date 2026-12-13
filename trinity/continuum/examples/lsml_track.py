"""Import the flat, integer-valued LSML/LSDP demo export as editable inputs.

This example intentionally does not import historical receipts as new effects.
A controller must allocate fresh wire IDs and recompute derived state hashes.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import subprocess


def compact(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def import_track(tool, scene_path, orders_path, destination, fps):
    scene = json.loads(scene_path.read_bytes(), object_pairs_hook=unique)
    data = json.loads(orders_path.read_bytes(), object_pairs_hook=unique)
    if not 1 <= fps <= 1000 or not data["orders"]:
        raise ValueError("invalid rate or no orders")
    # The fixture has ASCII property names and no fractional scene numbers.
    # Other LSML documents need the controller's full canonicalizer.
    declared = scene["scene_version"]
    unsigned = dict(scene, scene_version="sha256:" + "0" * 64)
    def supported(value):
        if isinstance(value, dict):
            return all(key.isascii() and supported(v) for key, v in value.items())
        if isinstance(value, list):
            return all(map(supported, value))
        return isinstance(value, (str, bool)) or value is None or (
            type(value) is int and abs(value) < 2**53)

    if not supported(unsigned):
        raise ValueError("use an LSML canonicalizer for this scene")
    actual = "sha256:" + hashlib.sha256(compact(unsigned).encode()).hexdigest()
    if declared != actual or data["scene"] != actual:
        raise ValueError("scene identity mismatch")

    lines = []
    previous = None
    for i, row in enumerate(data["orders"]):
        tx = row["transactionId"]
        if (type(row["frame"]) is not int or type(row["id"]) is not int or
                type(row["lsdpSequence"]) is not int or row["lsdpSequence"] < 1 or
                row["frame"] != i or row["id"] != i + 1 or not math.isfinite(row["timeSec"]) or
                abs(row["timeSec"] - i / fps) > 0.000001 or
                not re.fullmatch("[a-f0-9]{32}", tx)):
            raise ValueError(f"invalid order {i}")
        if previous is not None and (row["lsdpSequence"] != previous["lsdpSequence"] + 1
                                     or row["beforeHash"] != previous["stateHash"]):
            raise ValueError(f"discontinuous history at {i}")
        if not all(re.fullmatch("tree-sha256:[a-f0-9]{64}", row[k])
                   for k in ("beforeHash", "stateHash")):
            raise ValueError("unexpected state digest")
        patch = row["patch"]
        if (not isinstance(patch, dict) or not patch or patch.keys() - scene["defaults"].keys() or
                any(isinstance(v, (list, dict)) for v in patch.values())):
            raise ValueError(f"unknown binding at {i}")
        lines.append(f"{i * 10**9 // fps}\t{tx}\t{compact(patch)}\n")
        previous = row

    basis = hashlib.sha256(compact({
        "scene": declared, "fps": fps, "initial": data["orders"][0]["beforeHash"],
        "adapter": "flat-lsml-patch/1",
    }).encode()).hexdigest()
    lines.append(f"end\t{len(data['orders'])}\n")
    receipt = subprocess.check_output(
        [tool, "inputs-v1", destination, "lsml-lsdp/1", basis], input="".join(lines).encode())
    return basis, receipt.decode().strip().split("\t")[2]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tool", type=Path)
    parser.add_argument("scene", type=Path)
    parser.add_argument("orders", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--fps", type=int, default=60)
    args = parser.parse_args()
    basis, head = import_track(args.tool.resolve(), args.scene, args.orders, args.destination, args.fps)
    print(f"profile=lsml-lsdp/1 basis={basis} head={head}")
