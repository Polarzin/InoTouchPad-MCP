"""Discover or record the public C6 software PLC over anonymous loopback OPC UA.

The only input read from InoProShop MCP is examples/c6/interface.json.
Discovery and identity checks adapted from an earlier local InoProShop MCP
source snapshot (external_runtime.py, see THIRD-PARTY.md),
Copyright (c) 2026 InoProShop MCP contributors, MIT license.
"""
from __future__ import annotations

import argparse
import asyncio
from contextlib import aclosing, suppress
import json
import math
from pathlib import Path
import re
import time

PRODUCT = "CODESYS SoftMotion Win V3"
COMMANDS = {"Enable", "Prepare", "Execute", "StopCommand"}
WIRE_TYPES = {"BOOL": "Boolean", "UDINT": "UInt32", "DINT": "Int32", "LREAL": "Double"}


def _fields(public_root):
    spec = json.loads((public_root / "examples/c6/interface.json").read_text(encoding="utf-8-sig"))
    if not isinstance(spec, dict):
        raise ValueError("Expected the public C6 interface")
    fields = spec.get("fields")
    if (spec.get("case") != "c6" or spec.get("program") != "FlyingShearDemo"
            or not isinstance(fields, dict) or len(fields) != 48 or not COMMANDS <= fields.keys()):
        raise ValueError("Expected the public 48-field C6 interface")
    for name, field in fields.items():
        writable = name in COMMANDS
        if (not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name) or not isinstance(field, dict)
                or not isinstance(field.get("iec"), str) or field["iec"] not in WIRE_TYPES
                or field.get("ua") != WIRE_TYPES[field["iec"]]
                or field.get("write", False) is not writable or (writable and field["ua"] != "Boolean")):
            raise ValueError("Unsupported C6 field definition: " + name)
    return fields


def _validate_config(config):
    if not isinstance(config, dict) or set(config) != {"endpoint", "expected_product", "expected_version"}:
        raise ValueError("Use the anonymous software demo binding")
    endpoint, version = config["endpoint"], config["expected_version"]
    match = isinstance(endpoint, str) and re.fullmatch(r"opc\.tcp://127\.0\.0\.1:([1-9][0-9]{0,4})/?", endpoint)
    if (not match or not 1024 <= int(match[1]) <= 65535 or config["expected_product"] != PRODUCT
            or not isinstance(version, str) or not version.strip()):
        raise ValueError("Specify the installed SoftMotion product/version and a 127.0.0.1 demo port")


def _validate_nodes(nodes, fields):
    if not isinstance(nodes, dict) or nodes.keys() != fields.keys():
        raise ValueError("Expected the complete set of C6 nodes")
    namespaces = set()
    for name, node in nodes.items():
        if not isinstance(node, str):
            raise ValueError(f"Expected a C6 node ID for {name}")
        ns, _, symbol = node.partition(";")
        if (not re.fullmatch(r"ns=[1-9][0-9]{0,4}", ns) or int(ns[3:]) > 65535
                or symbol != f"s=|var|{PRODUCT}.Application.FlyingShearDemo.{name}"):
            raise ValueError(f"Unexpected C6 node for {name}")
        namespaces.add(ns)
    if len(namespaces) != 1:
        raise ValueError("Expected one C6 application namespace")


class LocalRuntime:
    @staticmethod
    async def configured_client(binding, timeout=5):
        config = binding.get("connection", binding)
        _validate_config(config)
        if binding.get("endpoint") != config["endpoint"]:
            raise ValueError("Binding endpoint differs from connection settings")
        from asyncua import Client
        return Client(config["endpoint"], timeout=timeout)

    @staticmethod
    async def check_identity(client, binding):
        from asyncua import ua
        config = binding.get("connection", binding)
        info = await client.get_node(ua.ObjectIds.Server_ServerStatus_BuildInfo).read_value()
        if (info.ProductName, info.SoftwareVersion) != (config["expected_product"], config["expected_version"]):
            raise ValueError("Software PLC product/version differs from the configured target")
        return {"product": info.ProductName, "version": info.SoftwareVersion}

    @staticmethod
    async def checked_nodes(client, nodes, fields):
        from asyncua import ua
        _validate_nodes(nodes, fields)
        result = []
        for name, definition in fields.items():
            node = client.get_node(nodes[name])
            if (await node.read_data_type_as_variant_type()).name != definition["ua"]:
                raise ValueError("Symbol type differs: " + name)
            access = await node.get_user_access_level()
            if (ua.AccessLevel.CurrentRead not in access
                    or (ua.AccessLevel.CurrentWrite in access) != (name in COMMANDS)):
                raise ValueError("Symbol permissions differ: " + name)
            result.append(node)
        return result


async def discover(config, public_root):
    _validate_config(config)
    fields = _fields(Path(public_root))
    client = await LocalRuntime.configured_client(config)
    from asyncua import ua
    try:
        await client.connect()
        identity = await LocalRuntime.check_identity(client, config)
        queue, seen, found = [(client.nodes.objects, [])], set(), {}
        while queue:
            node, route = queue.pop(0)
            nid = node.nodeid.to_string()
            if nid in seen:
                continue
            seen.add(nid)
            if len(seen) > 2000:
                raise ValueError("Browse limit exceeded. Use the isolated software application")
            for child in await node.get_children_descriptions():
                name = child.BrowseName.Name
                short = name.rsplit(".", 1)[-1]
                child_id = child.NodeId.to_string()
                is_program = "FlyingShearDemo" in route or ".FlyingShearDemo." in child_id
                if child.NodeClass == ua.NodeClass.Variable and short in fields and is_program:
                    if short in found and found[short] != child_id:
                        raise ValueError("Ambiguous application symbol: " + short)
                    found[short] = child_id
                elif child.NodeClass == ua.NodeClass.Object and len(route) < 16:
                    queue.append((client.get_node(child.NodeId), route + [name]))
        await LocalRuntime.checked_nodes(client, found, fields)
        return {"case": "c6", "endpoint": config["endpoint"], "connection": config,
                "nodes": found, "identity": identity, "discovery_writes": 0}
    finally:
        await client.disconnect()


def _load(binding: Path, public_root: Path):
    fields = _fields(public_root)
    data = json.loads(binding.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Expected a C6 binding")
    config = data.get("connection")
    _validate_config(config)
    if (data.get("case") != "c6" or type(data.get("discovery_writes")) is not int
            or data["discovery_writes"] != 0
            or config["endpoint"] != data.get("endpoint")
            or data.get("identity") != {"product": PRODUCT, "version": config["expected_version"]}):
        raise ValueError("Expected a matching local SoftMotion discovery result")
    _validate_nodes(data.get("nodes"), fields)
    return LocalRuntime, data, fields


def _values(fields, readings):
    if len(readings) != len(fields):
        return None
    values = {}
    for name, result in zip(fields, readings):
        variant = result.Value
        if not result.StatusCode.is_good() or variant is None:
            return None
        kind, value = fields[name]["ua"], variant.Value
        if variant.VariantType.name != kind:
            return None
        if ((kind == "Boolean" and type(value) is not bool)
                or (kind in ("Int32", "UInt32") and type(value) is not int)
                or (kind == "Double" and (type(value) is not float or not math.isfinite(value)))):
            return None
        values[name] = value
    return values


async def samples(binding: Path, public_root: Path, start: float, interval: float = 0.05):
    """Yield one complete read or a gap marker. Use aclosing() when ending early."""
    if not 0.020 <= interval <= 0.050 or not math.isfinite(start) or start > time.perf_counter():
        raise ValueError("Use 20–50 ms and an existing perf_counter() origin")
    api, data, fields = _load(Path(binding), Path(public_root))
    from asyncua.ua import UaError

    session = 0
    while True:
        client = await api.configured_client(data, timeout=2)
        try:
            await client.connect()
            await api.check_identity(client, data)
            nodes = await api.checked_nodes(client, data["nodes"], fields)
            session += 1
            while True:
                tick = time.perf_counter()
                readings = await client.read_attributes(nodes)
                elapsed = time.perf_counter() - start
                values = _values(fields, readings)
                if values is None:
                    yield {"t": elapsed, "valid": False}
                else:
                    yield {"t": elapsed, "valid": True, "session": session, "values": values}
                # Skip missed periods rather than issue a burst of catch-up reads.
                await asyncio.sleep(max(0, tick + interval - time.perf_counter()))
        except (OSError, asyncio.TimeoutError, UaError):
            yield {"t": time.perf_counter() - start, "valid": False}
        finally:
            with suppress(Exception):
                await client.disconnect()
        await asyncio.sleep(1)


async def _record(args):
    if args.output.exists():
        raise FileExistsError(args.output)
    summary = {"valid": 0, "invalid": 0}
    start = time.perf_counter()
    async with aclosing(samples(args.binding, args.public_root, start, args.interval)) as stream:
        first = await anext(stream)
        with args.output.open("x", encoding="utf-8") as file:
            row = first
            while True:
                print(json.dumps(row, allow_nan=False, separators=(",", ":")), file=file, flush=True)
                summary["valid" if row["valid"] else "invalid"] += 1
                if row["t"] >= args.duration:
                    break
                row = await anext(stream)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public-root", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--discover", action="store_true", help="Save a verified local C6 binding")
    mode.add_argument("--binding", type=Path, help="Record feedback using an existing binding")
    parser.add_argument("--endpoint", help="Explicit opc.tcp://127.0.0.1:PORT for discovery")
    parser.add_argument("--expected-product", choices=[PRODUCT])
    parser.add_argument("--expected-version")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--duration", type=float, default=45, help="Capture duration in seconds")
    parser.add_argument("--interval", type=float, default=0.05, help="Seconds between reads (0.02–0.05)")
    args = parser.parse_args()
    config = {key: getattr(args, key) for key in ("endpoint", "expected_product", "expected_version")}
    if args.discover:
        if not all(config.values()):
            parser.error("Discovery requires --endpoint, --expected-product and --expected-version")
        if args.output.exists():
            parser.error("Choose a fresh output file")
        data = asyncio.run(discover(config, args.public_root))
        with args.output.open("x", encoding="utf-8") as file:
            json.dump(data, file, ensure_ascii=False, indent=2)
        return
    if any(value is not None for value in config.values()):
        parser.error("Use connection arguments only with --discover")
    if not math.isfinite(args.duration) or args.duration <= 0:
        parser.error("Provide a positive duration")
    summary = asyncio.run(_record(args))
    print(json.dumps(summary))
    if not summary["valid"]:
        parser.exit(1, "No valid C6 readings. The output contains gaps only.\n")


if __name__ == "__main__":
    main()
