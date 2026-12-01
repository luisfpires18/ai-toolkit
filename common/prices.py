"""Per-operation prices from common/prices.json: {provider: {operation: {model: {credits, source, checked, verified}}}}.
Stdlib only. verified false means the figure came from a benchmark, not the provider's price page. Operation names use
underscores ("text-to-3d" is read as "text_to_3d"); model None reads "default"."""
import json
from pathlib import Path

PATH = Path(__file__).with_name("prices.json")


def price(provider, operation, model=None):
    """{"cost", "unit", "source", "checked", "verified"} of one operation; ValueError names what is unknown."""
    table = json.loads(PATH.read_text(encoding="utf-8"))
    op, key = operation.replace("-", "_"), model or "default"
    try:
        found = table[provider][op][key]
    except KeyError:
        raise ValueError(f"no price for {provider} {op} {key} in {PATH.name}") from None
    return {"cost": found["credits"], "unit": "credits", "source": found["source"], "checked": found["checked"],
            "verified": found["verified"]}
