"""Lyria routes, plan on every route and the gated generate adapter (AIT-035). urlopen raises unless a test hands
it a recorded reply, so no network call and no paid call."""
import base64
import contextlib
import io
import json
import re
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds audio/ and common/
sys.path.insert(0, str(Path(__file__).resolve().parent))
from audio import cli, lyria  # noqa: E402
from common import licences, prices, usage  # noqa: E402
from test_plan import OWNER, PlanCase  # noqa: E402

USD = {"approved": "2026-12-01", "usd": 1, "ref": "68"}
SONG = b"ID3 fake mp3 bytes"


class Reply(io.BytesIO):
    """A recorded urlopen reply."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def interaction(data=SONG):
    """A Gemini API / Vertex Interactions reply with lyrics and one MP3 block (shape from the docs)."""
    return {"id": "i1", "status": "completed", "object": "interaction", "steps": [
        {"type": "model_output", "content": [{"type": "text", "text": "[Verse] la la"}]},
        {"type": "model_output", "content": [{"type": "audio", "mime_type": "audio/mpeg",
                                              "data": base64.b64encode(data).decode()}]}]}


class LyriaTest(PlanCase):
    def setUp(self):
        super().setUp()
        self.project(OWNER, "commercial: false")
        self.state = self.root / "state"

    def allow(self, route):
        """licences.json with route allowed and owner_approved: the owner's decision, never the toolkit's."""
        table = json.loads(licences.PATH.read_text(encoding="utf-8"))
        table["routes"][route].update(commercial="allowed", owner_approved="2026-12-02")
        path = self.root / "licences.json"
        path.write_text(json.dumps(table), encoding="utf-8")
        patch = mock.patch.object(licences, "PATH", path)
        patch.start()
        self.addCleanup(patch.stop)

    def authorize(self, route):
        (self.state / "billing.json").write_text(json.dumps({route: "2026-12-02"}), encoding="utf-8")

    def plan(self, route, model, **job):
        return self.run_plan(category="music", model=model, route=route, prompt="calm harp loop",
                             issue={"budget": USD}, **job)

    def generate(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["generate", str(self.root / "hit" / "plan.json"), "--dest", str(self.root / "audio"),
                             "--registry", str(self.root / "assets.md"), "--report", str(self.root / "gen.json")])
        return code, out.getvalue().strip(), json.loads((self.root / "gen.json").read_text())

    def test_every_route_lists_models_price_source_terms_and_check_date(self):
        for route, entry in lyria.routes().items():
            self.assertIn(route, licences.load())
            self.assertTrue(entry["models"], route)
            for key in ("price_source", "terms", "quota_source", "docs"):
                self.assertTrue(entry[key].startswith("https://"), f"{route} {key}")
            self.assertRegex(entry["verified"], r"^\d{4}-\d{2}-\d{2}$")
            self.assertTrue(entry["quota"] and entry["price"])
            for model in entry["models"] if entry["execution"] == "api" else ():
                self.assertEqual(prices.price("lyria", "music", model, route)["route"], route)
        self.assertEqual(lyria.routes()["lyria/gemini-app"]["execution"], "handoff")

    def test_plan_works_for_every_route(self):
        for route in ("lyria/gemini-api", "lyria/vertex-ai"):
            self.assertTrue(self.plan(route, "lyria-3-pro-preview")[1].startswith("FAIL: api billing not authorized"))
        self.authorize("lyria/vertex-ai")
        for model, usd in (("lyria-3-pro-preview", 0.08), ("lyria-3-clip-preview", 0.04), ("lyria-002", 0.06)):
            code, line, plan = self.plan("lyria/vertex-ai", model)
            self.assertEqual((code, line, plan["status"]), (0, "PASS", "READY"))
            self.assertEqual((plan["estimate"]["total"], plan["estimate"]["route"]), (usd, "lyria/vertex-ai"))
        code, line, plan = self.plan("lyria/gemini-app", None)
        self.assertEqual((code, plan["status"], plan["estimate"]), (0, "HANDOFF", None))
        self.assertTrue(line.startswith("WAIT: handoff: lyria/gemini-app is never automated"), line)
        self.assertIn("--route lyria/gemini-app", line)

    def test_generate_on_a_route_not_allowed_fails_before_any_network_call(self):
        self.authorize("lyria/gemini-api")
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
            self.assertEqual(self.plan("lyria/gemini-api", "lyria-3.5")[:2], (0, "PASS"))
            code, line, _ = self.generate()  # licences.json: unknown, so execution stays disabled
        self.assertEqual(code, 1)
        self.assertTrue(line.startswith("FAIL: lyria: execution disabled: lyria/gemini-api is commercial unknown"))
        self.plan("lyria/gemini-app", None)
        code, line, _ = self.generate()
        self.assertTrue(line.startswith("FAIL: not ready, nothing generated: handoff:"), line)
        self.assertEqual(usage.entries(), [])  # no ledger line: nothing was called
        self.assertFalse((self.root / "audio").exists())

    def test_gate_names_unverified_routes_models_and_credentials(self):
        ok = {"commercial": "allowed", "owner_approved": "2026-12-02"}
        self.assertIn("not a verified route", lyria.gate("lyria/realtime", "lyria-realtime-exp", ok, {}))
        self.assertIn("handoff only, never automated", lyria.gate("lyria/gemini-app", "app", ok, {}))
        self.assertIn("model lyria-3 is not a verified", lyria.gate("lyria/vertex-ai", "lyria-3", ok, {}))
        self.assertEqual(lyria.gate("lyria/vertex-ai", "lyria-002", ok, {"GOOGLE_CLOUD_PROJECT": "p"}),
                         "lyria: GOOGLE_CLOUD_ACCESS_TOKEN not set: nothing generated")
        self.assertIsNone(lyria.gate("lyria/gemini-api", "lyria-3.5", ok, {"GEMINI_API_KEY": "k"}))

    def test_mocked_verified_route_imports_file_with_ledger_line_and_provenance(self):
        self.allow("lyria/gemini-api")
        self.authorize("lyria/gemini-api")
        reply = mock.Mock(return_value=Reply(json.dumps(interaction()).encode()))
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}):
            self.assertEqual(self.plan("lyria/gemini-api", "lyria-3.5")[:2], (0, "PASS"))
            with mock.patch("urllib.request.urlopen", reply):
                code, line, report = self.generate()
        self.assertEqual((code, line), (0, "PASS"))
        sent = reply.call_args[0][0]
        self.assertEqual(sent.full_url, "https://generativelanguage.googleapis.com/v1beta/interactions")
        self.assertEqual(sent.get_header("X-goog-api-key"), "test-key")
        self.assertEqual(json.loads(sent.data), {"model": "lyria-3.5", "input": "calm harp loop"})
        song = self.root / "audio" / "hit.mp3"
        self.assertEqual(song.read_bytes(), SONG)
        record = json.loads((self.root / "audio" / "hit.mp3.provenance.json").read_text())
        self.assertEqual((record["source"], record["model"], record["lyrics"]), ("lyria", "lyria-3.5", "[Verse] la la"))
        self.assertEqual(record["licence_check"]["route"], "lyria/gemini-api")
        [line] = usage.entries()
        self.assertEqual((line["provider"], line["estimated"], line["actual"], line["unit"], line["issue"]),
                         ("lyria", 0.08, 0.08, "usd", "68"))
        self.assertEqual(report["ledger_id"], line["id"])
        self.assertRegex((self.root / "assets.md").read_text(), re.compile(r"hit.*lyria", re.I))

    def test_vertex_lyria_002_uses_predict_and_keeps_wav(self):
        self.allow("lyria/vertex-ai")
        self.authorize("lyria/vertex-ai")
        wav = {"predictions": [{"audioContent": base64.b64encode(b"RIFF").decode(), "mimeType": "audio/wav"}]}
        reply = mock.Mock(return_value=Reply(json.dumps(wav).encode()))
        env = {"GOOGLE_CLOUD_PROJECT": "woo", "GOOGLE_CLOUD_ACCESS_TOKEN": "t"}
        with mock.patch.dict("os.environ", env), mock.patch("urllib.request.urlopen", reply):
            self.plan("lyria/vertex-ai", "lyria-002")
            self.assertEqual(self.generate()[:2], (0, "PASS"))
        self.assertEqual(reply.call_args[0][0].full_url, "https://aiplatform.googleapis.com/v1/projects/woo/locations/"
                         "global/publishers/google/models/lyria-002:predict")
        self.assertEqual((self.root / "audio" / "hit.wav").read_bytes(), b"RIFF")

    def test_failed_call_keeps_no_file_and_leaves_the_ledger_line_unsettled(self):
        self.allow("lyria/gemini-api")
        self.authorize("lyria/gemini-api")
        empty = mock.Mock(return_value=Reply(json.dumps({"status": "failed", "steps": []}).encode()))
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "k"}), mock.patch("urllib.request.urlopen", empty):
            self.plan("lyria/gemini-api", "lyria-3-clip-preview")
            code, line, _ = self.generate()
        self.assertEqual(code, 1)
        self.assertIn("no audio in the reply (status failed)", line)
        self.assertFalse((self.root / "audio").exists())
        self.assertIsNone(usage.entries()[0]["actual"])
