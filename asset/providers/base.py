"""The provider adapter interface and the HTTP helpers every adapter shares. System Python, stdlib only, no bpy.

A job is a dict: provider, operation ("text-to-3d"), model (None: the adapter's default; or a model an asset/profiles file names), settings ({}), reference
(None, or a reference.json dict), class (optional: "character" turns on the pose gate), prompt, name and out (the asset folder). An adapter only ever talks to its own provider: a missing key, a short
balance or a provider error raises ProviderError naming it, and nothing hands the job to another provider.
"""
import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the folder that holds common/
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # asset/: reference.py, generation.py are stdlib only
from common import prices  # noqa: E402
import generation  # noqa: E402
import reference  # noqa: E402

POLL = 10  # seconds between task polls; tests set 0
TIMEOUT = 1800


def http(url, data=None, key=None, auth="Authorization"):
    """GET, or POST when data is given; returns the decoded JSON."""
    headers = {"Content-Type": "application/json", "User-Agent": "ai-toolkits-asset"}
    if key:
        headers[auth] = f"Bearer {key}" if auth == "Authorization" else key
    body = json.dumps(data).encode() if data is not None else None
    with urllib.request.urlopen(urllib.request.Request(url, body, headers), timeout=60) as reply:
        return json.load(reply)


def fetch(url, path):
    """Download url to path; returns the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, headers={"User-Agent": "ai-toolkits-asset"})
    with urllib.request.urlopen(request, timeout=300) as reply:
        path.write_bytes(reply.read())
    return path


def wait(poll):
    """poll() -> (state, task) with state 'done', 'failed' or anything else; returns the finished task."""
    end = time.time() + TIMEOUT
    while time.time() < end:
        state, task = poll()
        if state == "done":
            return task
        if state == "failed":
            raise RuntimeError(f"task failed: {task}")
        time.sleep(POLL)
    raise TimeoutError(f"task not finished after {TIMEOUT} s")


class ProviderError(RuntimeError):
    """A failure of one provider; the message starts with its label."""


class Provider:
    """One provider. Subclasses set the class fields and implement balance() and submit(job)."""
    name = ""  # the usage.PRICES key and the --provider value
    label = ""  # the assets.md Source cell
    licence = ""
    key_variable = None  # the environment variable with the API key; None: no key needed
    capabilities = {}  # operation -> the default model, as written to provenance.json
    price_models = {}  # operation -> the prices.json model key (default: "default")
    price_steps = {}  # operation -> the prices.json operations it is made of (default: the operation itself)
    native_pose = False  # True: the provider poses a character itself (a T-pose mode), so a stance reference passes
    profiles = True  # False: a library, not a generator; produce plans a fetch without a generation profile

    def __init__(self, env=None):
        self.env = env or {}
        self.key = self.env.get(self.key_variable) if self.key_variable else None

    def fail(self, reason):
        return ProviderError(f"{self.label}: {reason}")

    def price(self, op, model=None):
        """{"cost", "unit", "source", "checked", "verified"} of one operation from common/prices.json, summed over
        price_steps. ProviderError when prices.json has no such price."""
        try:
            steps = [prices.price(self.name, step, model or self.price_models.get(op))
                     for step in self.price_steps.get(op, [op])]
        except ValueError as error:
            raise self.fail(str(error)) from None
        return {**steps[0], "cost": sum(s["cost"] for s in steps), "checked": min(s["checked"] for s in steps),
                "verified": all(s["verified"] for s in steps)}

    def balance(self):
        """The account's credits now, or None when the provider has no balance."""
        return None

    def plan(self, job):
        """What submit(job) would do and cost, read-only: {provider, operation, model, cost, unit, balance}.
        Raises ProviderError when the operation or model (the default or one a profile names) is not offered,
        the key is missing or the balance short."""
        op = job.get("operation", "text-to-3d")
        if op not in self.capabilities:
            raise self.fail(f"cannot do {op} (offers: {', '.join(self.capabilities)})")
        if job.get("model") not in (None, self.capabilities[op], *generation.models(self.name, op)):
            raise self.fail(f"model {job['model']!r} is in no {self.name} {op} profile (asset/profiles/{self.name}/)")
        issues = reference.pose_issues(job.get("class"), job.get("reference"), self)
        if issues:
            raise ProviderError("; ".join(issues))
        if self.key_variable and not self.key:
            raise self.fail(f"{self.key_variable} not set")
        price = self.price(op, job.get("model"))
        credits = self.balance()
        if credits is not None and credits < price["cost"]:
            raise self.fail(f"balance {credits} below {price['cost']} {price['unit']}")
        return {"provider": self.name, "operation": op, "model": job.get("model") or self.capabilities[op], **price,
                "balance": credits}

    def submit(self, job):
        """Run the job; returns a result dict: file (None when nothing was found), task_id, model, plus fields the
        adapter's record() reads."""
        raise NotImplementedError

    def record(self, result):
        """The assets.md and provenance.json fields of a finished result: {source, licence, model}."""
        return {"source": self.label, "licence": self.licence, "model": result.get("model")}
