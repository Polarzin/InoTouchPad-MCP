"""Offline tests for observe.py. Run with python -B examples/c6/test_observe.py."""
import asyncio
from contextlib import aclosing, nullcontext
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import sys
from io import StringIO
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import AsyncMock, Mock, patch

spec = spec_from_file_location("c6_observe", Path(__file__).with_name("observe.py"))
observe = module_from_spec(spec)
spec.loader.exec_module(observe)

# Exercise all wire types without shipping a PLC binding or requiring a checkout.
TYPES = {"Enable": "Boolean", "CutState": "Int32", "CutCount": "UInt32", "FeedActual": "Double"}
TYPES.update({key: "Boolean" for key in ("Prepare", "Execute", "StopCommand")})
TYPES.update({f"Axis{i}": "Double" for i in range(41)})
IEC = {"Boolean": "BOOL", "UInt32": "UDINT", "Int32": "DINT", "Double": "LREAL"}
FIELDS = {k: {"ua": kind, "iec": IEC[kind], "write": k in observe.COMMANDS} for k, kind in TYPES.items()}
INTERFACE = {"case": "c6", "program": "FlyingShearDemo", "fields": FIELDS}
VALUES = {"Boolean": True, "Int32": -1, "UInt32": 2, "Double": 1.25}


def reading(kind, value, good=True):
    return Obj(StatusCode=Obj(is_good=lambda: good),
               Value=Obj(VariantType=Obj(name=kind), Value=value))


GOOD = [reading(kind, VALUES[kind]) for kind in TYPES.values()]


def binding(endpoint="opc.tcp://127.0.0.1:4855", product=observe.PRODUCT):
    return {
        "case": "c6", "endpoint": endpoint, "discovery_writes": 0,
        "connection": {"endpoint": endpoint, "expected_product": product, "expected_version": "test"},
        "identity": {"product": product, "version": "test"},
        "nodes": {k: f"ns=4;s=|var|{product}.Application.FlyingShearDemo.{k}" for k in FIELDS},
    }


class BindingTests(unittest.TestCase):
    def test_local_discovery_only(self):
        with patch.object(Path, "read_text") as read:
            def load(data):
                read.side_effect = [json.dumps(INTERFACE), json.dumps(data)]
                return observe._load(Path("binding"), Path("root"))

            clean = binding()
            self.assertEqual(load(clean)[1:], (clean, FIELDS))
            swapped = {**clean["nodes"], "Enable": clean["nodes"]["CutState"]}
            mixed = {**clean["nodes"], "Enable": clean["nodes"]["Enable"].replace("ns=4", "ns=8")}
            for change in [
                binding(endpoint="opc.tcp://192.0.2.10:4855"),
                {**binding(product="Other"), "nodes": clean["nodes"]},
                {"endpoint": "opc.tcp://127.0.0.1:4856"}, {"case": "c4"}, {"discovery_writes": 1},
                {"identity": {}}, {"nodes": {}}, {"nodes": swapped}, {"nodes": mixed},
                {"connection": {**clean["connection"], "username_env": "USER"}},
            ]:
                with self.subTest(fields=list(change)), self.assertRaises(ValueError):
                    load({**clean, **change})

    def test_discovery_cli_and_output_guard(self):
        buf = StringIO()
        args = ["observe.py", "--discover", "--public-root", "public", "--endpoint", binding()["endpoint"],
                "--expected-product", observe.PRODUCT, "--expected-version", "test", "--output", "out.json"]
        with (patch.object(sys, "argv", args), patch.object(sys, "stderr", StringIO()),
              patch.object(Path, "exists", side_effect=[False, True]),
              patch.object(Path, "open", return_value=nullcontext(buf)) as output,
              patch.object(observe, "discover", return_value=binding()) as discover):
            observe.main()
            self.assertEqual(json.loads(buf.getvalue()), binding())
            with self.assertRaises(SystemExit):
                observe.main()
            discover.assert_awaited_once_with(binding()["connection"], Path("public"))
            output.assert_called_once_with("x", encoding="utf-8")

    def test_reject_modified_interface(self):
        for name, change in [("Enable", {"write": False}), ("CutState", {"write": True}),
                             ("CutCount", {"ua": "Double"}), ("FeedActual", {"iec": "BOOL"}),
                             ("Prepare", {"ua": "UInt32", "iec": "UDINT"})]:
            fields = {**FIELDS, name: {**FIELDS[name], **change}}
            with (self.subTest(name=name, change=change), self.assertRaises(ValueError),
                  patch.object(Path, "read_text", return_value=json.dumps({**INTERFACE, "fields": fields}))):
                observe._fields(Path("root"))

    def test_whole_frame_quality(self):
        expected = {key: VALUES[kind] for key, kind in TYPES.items()}
        self.assertEqual(observe._values(FIELDS, GOOD), expected)
        self.assertIsNone(observe._values(FIELDS, GOOD[:-1]))
        for i, invalid in [
            (0, reading("Boolean", True, good=False)), (0, reading("Boolean", 1)),
            (0, reading("Double", 1.0)), (1, reading("Int32", False)),
            (2, reading("UInt32", 1.0)), (3, reading("Double", float("nan"))),
            (3, reading("Double", float("inf"))),
        ]:
            with self.subTest(index=i, invalid=invalid):
                self.assertIsNone(observe._values(FIELDS, [*GOOD[:i], invalid, *GOOD[i+1:]]))


class DiscoveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.data = binding()
        self.config = self.data["connection"]
        self.info = Obj(ProductName=observe.PRODUCT, SoftwareVersion="test")
        self.ua = Obj(ObjectIds=Obj(Server_ServerStatus_BuildInfo=2260), NodeClass=Obj(Object=1, Variable=2),
                      AccessLevel=Obj(CurrentRead=0, CurrentWrite=1))
        self.symbols = []
        self.nodes = {2260: Obj(read_value=AsyncMock(return_value=self.info))}
        for key, nid in self.data["nodes"].items():
            self.symbols.append(Obj(NodeClass=2, BrowseName=Obj(Name=key), NodeId=Obj(to_string=lambda x=nid: x)))
            self.nodes[nid] = Obj(
                read_data_type_as_variant_type=AsyncMock(return_value=Obj(name=TYPES[key])),
                get_user_access_level=AsyncMock(return_value={0, 1} if key in observe.COMMANDS else {0}),
            )
        root = Obj(nodeid=Obj(to_string=lambda: "root"), get_children_descriptions=AsyncMock(return_value=self.symbols))
        self.conn = Obj(connect=AsyncMock(), disconnect=AsyncMock(), nodes=Obj(objects=root),
                        get_node=self.nodes.__getitem__)
        self.client = Mock(return_value=self.conn)
        for p in (
            patch.dict(sys.modules, {"asyncua": Obj(ua=self.ua, Client=self.client)}),
            patch.object(Path, "read_text", return_value=json.dumps(INTERFACE)),
        ):
            p.start()
            self.addCleanup(p.stop)

    async def test_complete_binding_and_metadata_only(self):
        result = await observe.discover(self.config, Path("public"))
        self.assertEqual(result, self.data)
        self.client.assert_called_once_with(self.config["endpoint"], timeout=5)
        self.conn.disconnect.assert_awaited_once()
        for nid in result["nodes"].values():
            self.nodes[nid].read_data_type_as_variant_type.assert_awaited_once()
            self.nodes[nid].get_user_access_level.assert_awaited_once()

    async def test_reject_before_connect(self):
        for change in [
            {"endpoint": "opc.tcp://192.0.2.1:4855"}, {"endpoint": "opc.tcp://127.0.0.1:65536"},
            {"endpoint": "opc.tcp://user@127.0.0.1:4855"}, {"expected_version": " "},
            {"expected_product": "Other"}, {"username_env": "USER"},
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                await observe.discover({**self.config, **change}, Path("public"))
        self.client.assert_not_called()

    async def test_refuse_wrong_server(self):
        self.info.SoftwareVersion = "different"
        with self.assertRaisesRegex(ValueError, "product/version"):
            await observe.discover(self.config, Path("public"))
        self.conn.nodes.objects.get_children_descriptions.assert_not_awaited()
        self.conn.disconnect.assert_awaited_once()

    async def test_missing_ambiguous_or_wrong_path(self):
        symbol = self.symbols.pop()
        with self.assertRaisesRegex(ValueError, "complete"):
            await observe.discover(self.config, Path("public"))
        self.symbols.append(symbol)
        wrong = Obj(NodeClass=2, BrowseName=symbol.BrowseName,
                    NodeId=Obj(to_string=lambda: "ns=4;s=|var|Other.Application.FlyingShearDemo.Axis40"))
        self.symbols.append(wrong)
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            await observe.discover(self.config, Path("public"))
        self.symbols.remove(symbol)
        with self.assertRaisesRegex(ValueError, "Unexpected C6 node"):
            await observe.discover(self.config, Path("public"))

    async def test_reject_wrong_type_and_permissions(self):
        for key, access in [("Enable", {0}), ("CutState", {0, 1}), ("CutCount", set())]:
            getter = self.nodes[self.data["nodes"][key]].get_user_access_level
            previous = getter.return_value
            getter.return_value = access
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "permissions"):
                await observe.discover(self.config, Path("public"))
            getter.return_value = previous
        node = self.nodes[self.data["nodes"]["Enable"]]
        node.read_data_type_as_variant_type.return_value = Obj(name="UInt32")
        with self.assertRaisesRegex(ValueError, "type"):
            await observe.discover(self.config, Path("public"))


def client(*reads):
    return Obj(connect=AsyncMock(), disconnect=AsyncMock(), get_node=lambda key: key,
               read_attributes=AsyncMock(side_effect=reads))


class CaptureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        # Simulate elapsed time without real sleeps or changes to the event loop clock.
        self.now = 10.0

        async def delay(seconds):
            self.now += seconds

        self.data = binding()
        self.first = client(GOOD, GOOD[:-1], ConnectionError())
        self.second = client(GOOD)
        self.api = Obj(configured_client=AsyncMock(side_effect=[self.first, self.second]),
                       check_identity=AsyncMock(),
                       checked_nodes=AsyncMock(return_value=list(self.data["nodes"].values())))
        fake_ua = Obj(UaError=type("UaError", (Exception,), {}))
        for p in (
            patch.dict(sys.modules, {"asyncua": Obj(ua=fake_ua), "asyncua.ua": fake_ua}),
            patch.object(observe, "_load", return_value=(self.api, self.data, FIELDS)),
            patch.object(observe, "time", Obj(perf_counter=lambda: self.now)),
            patch.object(observe, "asyncio", Obj(TimeoutError=asyncio.TimeoutError, sleep=delay)),
        ):
            p.start()
            self.addCleanup(p.stop)

    async def test_gaps_and_reconnect(self):
        async with aclosing(observe.samples("binding", "root", self.now, .025)) as stream:
            rows = [await anext(stream) for _ in range(4)]
        self.assertEqual([r["valid"] for r in rows], [True, False, False, True])
        for r in rows[1:3]:
            self.assertEqual(set(r), {"t", "valid"})
        self.assertEqual([rows[i]["session"] for i in (0, 3)], [1, 2])
        self.assertTrue(all(a["t"] < b["t"] for a, b in zip(rows, rows[1:])))
        self.assertAlmostEqual(rows[1]["t"], .025)
        self.assertEqual(self.api.check_identity.await_count, 2)
        self.assertEqual(self.api.checked_nodes.await_count, 2)
        for conn in (self.first, self.second):
            conn.read_attributes.assert_awaited_with([self.data["nodes"][key] for key in FIELDS])
            conn.disconnect.assert_awaited_once()

    async def test_identity_failure_stops_before_first_read(self):
        self.api.check_identity.side_effect = ValueError("wrong product")
        with self.assertRaises(ValueError):
            await anext(observe.samples("binding", "root", self.now))
        self.first.read_attributes.assert_not_awaited()
        self.first.disconnect.assert_awaited_once()
        self.api.configured_client.assert_awaited_once()

    async def test_cancellation_releases_session_without_reconnect(self):
        self.first.read_attributes.side_effect = asyncio.CancelledError()
        with self.assertRaises(asyncio.CancelledError):
            await anext(observe.samples("binding", "root", self.now))
        self.first.disconnect.assert_awaited_once()
        self.api.configured_client.assert_awaited_once()

    async def test_invalid_clock_or_interval(self):
        for origin, period in [(10, .019), (10, .051), (11, .03), (float("nan"), .03)]:
            with self.subTest(origin=origin, period=period), self.assertRaises(ValueError):
                await anext(observe.samples("binding", "root", origin, period))
        self.api.configured_client.assert_not_awaited()

    async def test_all_bad_readings_preserve_gaps(self):
        buf, path = StringIO(), Mock()
        path.exists.return_value = False
        path.open.return_value = nullcontext(buf)
        self.first.read_attributes.side_effect = [GOOD[:-1], GOOD[:-1]]
        args = Obj(binding="binding", public_root="root", output=path, duration=.04, interval=.05)
        self.assertEqual(await observe._record(args), {"valid": 0, "invalid": 2})
        rows = list(map(json.loads, buf.getvalue().splitlines()))
        self.assertEqual([row["valid"] for row in rows], [False, False])
        self.assertTrue(all("values" not in row for row in rows))
        self.first.disconnect.assert_awaited_once()

    async def test_jsonl_and_output_guard(self):
        buf, path = StringIO(), Mock()
        path.exists.side_effect = [False, True]
        path.open.return_value = nullcontext(buf)
        args = Obj(binding="binding", public_root="root", output=path, duration=.04, interval=.05)
        summary = await observe._record(args)
        self.assertEqual(summary, {"valid": 1, "invalid": 1})
        first, second = map(json.loads, buf.getvalue().splitlines())
        self.assertEqual(first["values"], {k: VALUES[t] for k, t in TYPES.items()})
        self.assertFalse(second["valid"])
        self.first.disconnect.assert_awaited_once()
        with self.assertRaises(FileExistsError):
            await observe._record(args)
        path.open.assert_called_once_with("x", encoding="utf-8")
        self.api.configured_client.assert_awaited_once()


class CaptureCliTests(unittest.TestCase):
    def test_all_gaps_fail_at_command_line(self):
        args = ["observe.py", "--public-root", "public", "--binding", "local", "--output", "feedback"]
        summary = {"valid": 0, "invalid": 2}
        with (patch.object(sys, "argv", args), patch.object(observe, "_record", return_value=summary),
              patch.object(sys, "stdout", StringIO()) as out, patch.object(sys, "stderr", StringIO()) as err,
              self.assertRaises(SystemExit) as stopped):
            observe.main()
        self.assertEqual(stopped.exception.code, 1)
        self.assertEqual(json.loads(out.getvalue()), summary)
        self.assertIn("No valid C6 readings", err.getvalue())


if __name__ == "__main__":
    unittest.main()
