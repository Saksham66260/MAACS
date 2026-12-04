import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def create_user(args):
    from sqlalchemy import func, select

    from backend.app.core.security import hash_password, password_problems
    from backend.app.db.init_db import init_database
    from backend.app.db.models import User
    from backend.app.db.session import SessionLocal

    init_database()
    problems = password_problems(args.password)
    if problems:
        sys.exit("Password must contain " + ", ".join(problems))
    with SessionLocal() as db:
        user = db.execute(select(User).where(func.lower(User.email) == args.email.lower())).scalar_one_or_none()
        if user:
            user.hashed_password = hash_password(args.password)
            user.role = args.role
            user.full_name = args.name or user.full_name
            user.is_active = True
            action = "Updated"
        else:
            user = User(email=args.email.lower(), full_name=args.name or args.email, role=args.role, hashed_password=hash_password(args.password))
            db.add(user)
            action = "Created"
        db.commit()
    print(f"{action} {args.role} {args.email}")


def init_db(_):
    from backend.app.db.init_db import init_database

    init_database()
    print("Database ready")


def convert(args):
    import torch

    from ai_engine.classification.architectures import load_classifier

    model, _ = load_classifier(args.source, args.arch, len(args.classes))
    torch.save({"state_dict": model.state_dict(), "arch": args.arch, "classes": args.classes, "version": args.version}, args.output)
    print(f"Wrote {args.output}")


def check_models(_):
    from ai_engine.registry import ModelRegistry

    registry = ModelRegistry.get()
    print("Loaded:", ", ".join(registry.warmup()) or "none")
    for item in registry.describe():
        print(f"  {item['title']:40s} {item['mode']:22s} {item['weights']}")


def analyze(args):
    import json

    from ai_engine.pipeline import AnalysisPipeline

    result = AnalysisPipeline().analyze(args.image, args.output, pixel_spacing_mm=args.spacing, ga_weeks=args.ga)
    summary = {
        "plane": result["plane"]["label"],
        "plane_confidence": result["plane"]["confidence"],
        "subplane": result["routing"]["subplane"],
        "measurements": {m["name"]: m["value_mm"] if m["value_mm"] is not None else f"{m['value_px']:.1f}px" for m in result["measurements"]},
        "findings": {f["condition"]: f.get("probability") for f in result["findings"]},
        "flags": [f["code"] for f in result["flags"]],
        "artifacts": [a["name"] for a in result["artifacts"]],
    }
    print(json.dumps(summary, indent=2))
    Path(args.output, "result.json").write_text(json.dumps(result, indent=2, default=str))


def main():
    parser = argparse.ArgumentParser(description="MAACS administration commands")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("create-user")
    p.add_argument("--email", required=True)
    p.add_argument("--password", required=True)
    p.add_argument("--name")
    p.add_argument("--role", choices=["admin", "clinician", "sonographer"], default="clinician")
    p.set_defaults(func=create_user)
    p = sub.add_parser("init-db")
    p.set_defaults(func=init_db)
    p = sub.add_parser("convert-checkpoint", help="Convert a legacy or folder-format checkpoint into the MAACS format")
    p.add_argument("--source", required=True)
    p.add_argument("--arch", required=True)
    p.add_argument("--classes", nargs="+", required=True)
    p.add_argument("--version", default="1.0.0")
    p.add_argument("--output", required=True)
    p.set_defaults(func=convert)
    p = sub.add_parser("check-models")
    p.set_defaults(func=check_models)
    p = sub.add_parser("analyze", help="Run the full pipeline on one image from the command line")
    p.add_argument("image")
    p.add_argument("--spacing", type=float)
    p.add_argument("--ga", type=float)
    p.add_argument("--output", default="analysis_output")
    p.set_defaults(func=analyze)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
