"""NMC registration check for doctor accounts.

India's NMC register has no official public API, so this module checks against
  1. a local registry file (data/nmc_registry.csv, filled in by an admin from the NMC register), and/or
  2. an optional HTTP verifier (NMC_VERIFY_URL) if you ever get access to one.
The result is advisory input to the admin; the admin's approval stays the final gate.
"""
import csv
import json
import re
import urllib.parse
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from app.config import settings

REGISTRY_FILE = Path(__file__).resolve().parents[1] / "data" / "nmc_registry.csv"
FORMAT_RE = re.compile(r"^[A-Z0-9][A-Z0-9/\-]{3,29}$")

VERIFIED, NOT_FOUND, NAME_MISMATCH, INACTIVE, BAD_FORMAT, UNAVAILABLE = (
    "verified", "not_found", "name_mismatch", "inactive", "bad_format", "unavailable")

MESSAGES = {
    VERIFIED: "Registration found in the NMC registry and the name matches.",
    NOT_FOUND: "This NMC registration number was not found in the registry.",
    NAME_MISMATCH: "The NMC number exists but is registered under a different name.",
    INACTIVE: "This NMC registration is not active (suspended or removed).",
    BAD_FORMAT: "That does not look like an NMC registration number.",
    UNAVAILABLE: "No NMC registry is configured, so this could not be checked automatically.",
}


@dataclass
class NmcResult:
    status: str

    @property
    def ok(self) -> bool:
        return self.status == VERIFIED

    @property
    def message(self) -> str:
        return MESSAGES[self.status]


def normalize(number: str) -> str:
    return re.sub(r"\s+", "", (number or "")).upper()


def _tokens(name: str) -> set[str]:
    name = re.sub(r"\b(dr|prof|mr|mrs|ms)\b\.?", " ", (name or "").lower())
    return set(re.findall(r"[a-z]+", name))


def _names_match(registered: str, submitted: str) -> bool:
    a, b = _tokens(registered), _tokens(submitted)
    return bool(a and b) and (a <= b or b <= a)  # tolerates a missing middle name


def _load_registry() -> dict[str, dict]:
    if not REGISTRY_FILE.is_file():
        return {}
    with REGISTRY_FILE.open(newline="", encoding="utf-8") as f:
        rows = csv.DictReader(line for line in f if not line.lstrip().startswith("#"))
        return {normalize(r["nmc_number"]): r for r in rows if r.get("nmc_number")}


def _remote_lookup(number: str):
    """Expected JSON from NMC_VERIFY_URL?number=...: {"found": bool, "name": str, "active": bool}."""
    url = settings.nmc_verify_url + ("&" if "?" in settings.nmc_verify_url else "?") + urllib.parse.urlencode({"number": number})
    headers = {"X-API-Key": settings.nmc_verify_key} if settings.nmc_verify_key else {}
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=8) as resp:
            data = json.load(resp)
    except Exception:
        return None
    if not data.get("found"):
        return {}
    return {"full_name": data.get("name", ""), "specialty": data.get("specialty", ""), "council": data.get("council", ""), "status": "active" if data.get("active", True) else "inactive"}


_CACHE: dict[str, tuple[float, tuple]] = {}
CACHE_SECONDS = 60


def clear_cache() -> None:
    _CACHE.clear()


def _find(number: str):
    """Live lookup -> (source_available, entry|None). Cached briefly; nothing is written to our database."""
    hit = _CACHE.get(number)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    entry, source_available = None, False
    if settings.nmc_verify_url:
        # A registry service is configured: it is the single source of truth (down = unavailable, fail closed).
        remote = _remote_lookup(number)
        if remote is not None:
            source_available, entry = True, (remote or None)
    else:
        registry = _load_registry()
        if registry:
            source_available, entry = True, registry.get(number)
    _CACHE[number] = (time.time(), (source_available, entry))
    return source_available, entry


def verify(number: str, full_name: str) -> NmcResult:
    number = normalize(number)
    if not FORMAT_RE.match(number):
        return NmcResult(BAD_FORMAT)
    source_available, entry = _find(number)
    if not source_available:
        return NmcResult(UNAVAILABLE)
    if entry is None:
        return NmcResult(NOT_FOUND)
    if (entry.get("status") or "active").strip().lower() != "active":
        return NmcResult(INACTIVE)
    if not _names_match(entry.get("full_name", ""), full_name):
        return NmcResult(NAME_MISMATCH)
    return NmcResult(VERIFIED)


def profile(number: str):
    """Doctor details fetched live from the registry (never stored by us), or None if the
    registration is missing/inactive/unreachable. Returns {"full_name", "specialty"}."""
    number = normalize(number)
    if not FORMAT_RE.match(number):
        return None
    available, entry = _find(number)
    if not available or entry is None or (entry.get("status") or "active").strip().lower() != "active":
        return None
    return {"full_name": entry.get("full_name") or "Verified doctor", "specialty": entry.get("specialty") or "Hematology",
            "council": entry.get("council") or ""}
