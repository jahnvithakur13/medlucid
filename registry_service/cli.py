"""Manage registry entries without the API.  Run from the project root:
  backend/venv/bin/python -m registry_service.cli add NMC-1234-XX "Anjali Mehta" --council "Delhi Medical Council" --note "checked on nmc.org.in 20 Nov"
  backend/venv/bin/python -m registry_service.cli list
  backend/venv/bin/python -m registry_service.cli deactivate NMC-1234-XX
  backend/venv/bin/python -m registry_service.cli remove NMC-1234-XX
  backend/venv/bin/python -m registry_service.cli import-csv backend/data/nmc_registry.csv
"""
import argparse
import csv

from registry_service import store


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("add"); a.add_argument("number"); a.add_argument("name")
    a.add_argument("--council"); a.add_argument("--specialty", default="Hematology"); a.add_argument("--note")
    sub.add_parser("list")
    d = sub.add_parser("deactivate"); d.add_argument("number")
    r = sub.add_parser("remove"); r.add_argument("number")
    i = sub.add_parser("import-csv"); i.add_argument("path")
    x = ap.parse_args()
    if x.cmd == "add":
        store.upsert(x.number, x.name, x.council, x.specialty, "active", x.note); print("saved", store.normalize(x.number))
    elif x.cmd == "list":
        for row in store.all_doctors():
            print(f"{row['nmc_number']:18} {row['full_name']:24} {row['status']:9} {row['specialty'] or ''}")
    elif x.cmd == "deactivate":
        row = store.get(x.number)
        if not row: raise SystemExit("not found")
        store.upsert(x.number, row["full_name"], row["council"], row["specialty"], "inactive", row["note"]); print("deactivated")
    elif x.cmd == "remove":
        print("removed" if store.delete(x.number) else "not found")
    elif x.cmd == "import-csv":
        n = 0
        with open(x.path, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(line for line in f if not line.lstrip().startswith("#")):
                if r.get("nmc_number"):
                    store.upsert(r["nmc_number"], r["full_name"], r.get("council"), r.get("specialty") or "Hematology",
                                 (r.get("status") or "active").lower(), "imported from CSV"); n += 1
        print("imported", n)


if __name__ == "__main__":
    main()
