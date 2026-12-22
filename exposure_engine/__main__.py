"""Run from the directory containing exposure_engine with python -m exposure_engine."""
import argparse
import json
import sqlite3
import tempfile
from collections import Counter
from datetime import datetime, timezone
from itertools import count
from pathlib import Path
from time import perf_counter

from . import analyze, compare, save
from .demo import demo
from .report import render
from .store import manifest
from .trends import points


def write_json(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")


def reserve_output(requested, *, number_demo=False):
    """Reserve a new directory atomically, even for simultaneous demo runs."""
    for number in count(1):
        path = requested if number == 1 else requested.with_name(f"{requested.name}-{number}")
        try:
            path.mkdir(mode=0o700, parents=True, exist_ok=False)
            return path
        except FileExistsError:
            if not number_demo or requested.name in ("", ".."):
                raise ValueError(f"Output already exists: {requested}. Choose a new folder with --out.") from None


def export(out, current, previous=None, *, synthetic=False):
    return write_snapshot(reserve_output(out), current, previous, synthetic=synthetic)


def write_snapshot(out, current, previous=None, *, synthetic=False):
    """Write into a freshly reserved output directory."""
    changes = compare(previous, current) if previous else []
    database = out / "evidence.sqlite3"
    started = perf_counter()
    if previous:
        save(database, previous)
    save(database, current)
    stored = round((perf_counter() - started) * 1000, 3)
    write_json(out / "evidence.json", current)
    write_json(out / "changes.json", changes)
    report = manifest(current)
    report['baseline_counts'] = points(previous)
    report.update(render(out, current, changes, previous["snapshot"] if previous else None, synthetic,
                         report['baseline_counts']))
    report.update(synthetic=synthetic, previous=previous["snapshot"] if previous else None,
                  changes=dict(Counter(row["change"] for row in changes)), storage_ms=stored,
                  written_utc=datetime.now(timezone.utc).isoformat())
    write_json(out / "run_manifest.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(prog="python -m exposure_engine",
                                     description="Collect Azure inventory or analyze local exports, then open the SQLite Workbench.")
    commands = parser.add_subparsers(dest="mode")
    setup = commands.add_parser("setup", help="Open the local guided setup")
    setup.add_argument("--no-open", action="store_true")
    live = commands.add_parser("run", help="Collect Azure data, process a fresh run and open the SQLite Workbench")
    live.add_argument("--tenants", type=Path, default=Path("tenants.json"), help="Tenant configuration file")
    live.add_argument("--only", help="Select one enabled tenant by its configured name")
    live.add_argument("--output-root", type=Path, default=Path.home()/"AzureExposureOutput",
                      help="Parent of private run folders (default ~/AzureExposureOutput)")
    live.add_argument("--previous", type=Path, help="Earlier raw folder with a matching Azure cloud manifest")
    live.add_argument("--device-code", action="store_true", help="Use device-code login")
    live.add_argument("--force-login", action="store_true", help="Request a fresh sign-in")
    live.add_argument("--sign-out", action="store_true", help="Disconnect after each tenant")
    sample = commands.add_parser("demo", help="Use temporary fictional inputs")
    read = commands.add_parser("import", help="Read a raw run directory, never a ZIP or a combined report")
    ui = commands.add_parser("workbench", help="Open a generated output folder with local SQLite reviews")
    ui.add_argument("folder", nargs="?", type=Path, help="Output folder. Omit for the built-in demo.")
    for command in (live, sample, read):
        command.add_argument("--workbench", action=argparse.BooleanOptionalAction, default=True,
                             help="Launch the SQLite Workbench by default. Use --no-workbench for batch exports.")
    for command in (live, sample, read, ui):
        command.add_argument("--db", type=Path, help="Local classification database for the Workbench")
        command.add_argument("--no-open", action="store_true", help="Print the private URL without opening a browser")
    sample.add_argument("--out", required=True, type=Path, help="Demo folder. Repeats add -2, -3 and so on.")
    read.add_argument("--out", required=True, type=Path, help="New private output directory")
    read.add_argument("run", type=Path)
    read.add_argument("--previous", type=Path, help="Earlier raw run from the same cloud")
    read.add_argument("--cloud", default="AzureCloud", help="Cloud namespace for both inputs")
    args = parser.parse_args()
    try:
        if args.mode in (None, "setup"):
            from .setup import launch_setup
            launch_setup(getattr(args, "no_open", False))
            return
        if args.mode == "workbench":
            from .workbench import launch
            launch(args.folder, args.db, args.no_open)
            return
        if not args.workbench and (args.db or args.no_open):
            parser.error("--db and --no-open cannot be used with --no-workbench")
        if args.mode == "run":
            from .collection import collect
            out, current, previous = collect(args)
            report = export(out, current, previous)
        elif args.mode == "demo":
            with tempfile.TemporaryDirectory() as tmp:
                prior, healthy, loss = (Path(tmp) / name for name in ("prior", "healthy", "loss"))
                demo(prior, earlier=True)
                demo(healthy)
                demo(loss, missing=True)
                # Keep the working example as the current snapshot. The failed
                # run is a separate comparison demonstrating the removal guard.
                current = analyze(healthy)
                failed = analyze(loss)
                results = compare(current, failed)
                previous = analyze(prior)
                out = reserve_output(args.out, number_demo=True)
                if out != args.out:
                    print(f"Kept {args.out} intact. Writing the new demo to {out}.")
                report = write_snapshot(out, current, previous, synthetic=True)
                write_json(out / "collection_loss.json", results)
                print(f"Simulated failed collection: {dict(Counter(c['change'] for c in results))}")
        else:
            for root in (args.run, args.previous):
                if root and args.out.resolve().is_relative_to(root.resolve()):
                    raise ValueError("Choose a separate output directory outside the raw run")
            previous = analyze(args.previous, args.cloud) if args.previous else None
            current = analyze(args.run, args.cloud)
            out = args.out
            report = export(out, current, previous)
        print(f"Snapshot {report['snapshot'][:12]} | {len(report['tenants'])} tenant(s) | "
              f"{report['analysis_ms']} ms analysis | {report['storage_ms']} ms storage")
        print(f"Unmatched tenant summaries: {len(report['unmatched'])} | Changes: {report['changes']}")
        for t in report["tenants"].values():
            states = Counter(item["status"] for item in t["coverage"].values())
            print(f"{t['counts']['entries']} entries | {t['counts']['attachments']} attachments | "
                  f"{len(t['warnings'])} warnings | Coverage: {dict(states)}")
        print("Review run_manifest.json for coverage. No live reachability or effective access checks performed.")
        print(f"Processed report folder: {out.resolve()}")
        if args.workbench:
            from .workbench import launch
            launch(out, args.db, args.no_open)
        else:
            print(f"Standalone report: {out.resolve() / 'Azure_Tenant_Exposure_Map.html'}")
            print(f'For persistent SQLite reviews: python -m exposure_engine workbench "{out.resolve()}"')
    except KeyboardInterrupt:
        parser.exit(130, "Run cancelled.\n")
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
