"""Headless CLI entrypoint for Handheld Theme Studio."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .builder_3ds import build_3ds_theme
from .builder_psv import build_psv_theme
from .config import DEFAULT_PORT
from .deployer import deploy_3ds_project, deploy_psv_project, probe_all_consoles
from .importer import import_existing_library
from .models import list_projects, load_consoles, load_project
from .server import run_server
from .validator import validate_3ds_bcstm, validate_3ds_zip, validate_psv_theme


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="handheld-theme-studio", description="3DS & PS Vita Theme Production Studio")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_srv = sub.add_parser("serve", help="Start local Aqua Web Studio server")
    p_srv.add_argument("--port", type=int, default=DEFAULT_PORT)

    p_imp = sub.add_parser("import-existing", help="Import existing scratch 3DS+PSV themes")
    p_imp.add_argument("--overwrite", action="store_true")

    p_val = sub.add_parser("validate", help="Run strict safety gate on a 3DS zip/bcstm or PSV folder")
    p_val.add_argument("target", help="Path to .zip, .bcstm, or PSV theme directory")

    p_bld = sub.add_parser("build", help="Build a project by ID")
    p_bld.add_argument("project_id")
    p_bld.add_argument("--target", choices=["3ds", "psv", "both"], default="both")

    sub.add_parser("probe", help="Probe configured handheld consoles over FTP")
    sub.add_parser("list", help="List projects in workspace")

    p_dep = sub.add_parser("deploy", help="Deploy a validated project to consoles")
    p_dep.add_argument("project_id")
    p_dep.add_argument("--force", action="store_true")
    p_dep.add_argument("--no-appdb", action="store_true")

    args = parser.parse_args(argv)

    if args.cmd == "serve":
        run_server(port=args.port)
        return 0

    if args.cmd == "import-existing":
        res = import_existing_library(overwrite=args.overwrite)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "list":
        for p in list_projects():
            print(f"{p['id']:24s} | {p['title']}")
        return 0

    if args.cmd == "validate":
        tp = Path(args.target)
        if tp.is_dir():
            res = validate_psv_theme(tp)
        elif tp.suffix.lower() == ".bcstm":
            res = validate_3ds_bcstm(tp)
        else:
            res = validate_3ds_zip(tp)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["passed"] else 2

    if args.cmd == "build":
        proj = load_project(args.project_id)
        if not proj:
            print(f"Project not found: {args.project_id}", file=sys.stderr)
            return 1
        if args.target in ("3ds", "both"):
            build_3ds_theme(proj, log_cb=print)
            proj = load_project(args.project_id)
        if args.target in ("psv", "both"):
            build_psv_theme(proj, log_cb=print)
        return 0

    if args.cmd == "probe":
        res = probe_all_consoles(load_consoles())
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "deploy":
        proj = load_project(args.project_id)
        if not proj:
            print(f"Project not found: {args.project_id}", file=sys.stderr)
            return 1
        consoles = load_consoles()
        c3 = [c for c in consoles if c["platform"] == "3ds" and c.get("enabled", True)]
        cp = [c for c in consoles if c["platform"] == "psv" and c.get("enabled", True)]
        if c3 and proj["build"].get("zip_3ds_path"):
            deploy_3ds_project(proj, c3, force=args.force, log_cb=print)
        if cp and proj["build"].get("dir_psv_path"):
            deploy_psv_project(proj, cp[0], register_db=not args.no_appdb, force=args.force, log_cb=print)
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
