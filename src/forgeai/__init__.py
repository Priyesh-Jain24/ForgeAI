"""ForgeAI command-line entry point."""

import json
import os
import subprocess
from argparse import ArgumentParser, Namespace
from importlib.metadata import version
from pathlib import Path

from .journal import Journal
from .live import DEFAULT_MODEL


def main() -> None:
    parser = ArgumentParser(prog="forgeai", description="ForgeAI development foundation")
    parser.add_argument("--version", action="version", version=f"ForgeAI {version('forgeai')}")
    commands = parser.add_subparsers(dest="command")
    fix = commands.add_parser(
        "fix-shipping", help="Live model with independent shipping grader"
    )
    fix.add_argument("root", type=Path)
    default_model = os.getenv("FORGEAI_MODEL") or DEFAULT_MODEL
    fix.add_argument("--model", default=default_model)
    fix.add_argument(
        "--task",
        default=(
            "Fix the shipping fee function. Customers below the free shipping threshold "
            "pay the existing flat fee. At or above the threshold shipping costs zero. "
            "Read the code and reproduce failures. Replace only the faulty return "
            "statement using a single Python conditional expression. Verify with tests."
        ),
    )
    fix.add_argument("--tokens", type=int, default=50000)
    fix.add_argument("--max-usd", type=float, default=0)
    fix.add_argument("--usd-per-million", type=float, default=0)
    fix.add_argument("--seconds", type=float, default=240)
    fix.add_argument("--allow-disclosure", action="store_true")
    fix.add_argument("--compare", action="store_true")
    demo = commands.add_parser("demo", help="Scripted Docker shipping recovery")
    demo.add_argument("root", type=Path)
    commands.add_parser("history").add_argument("id", nargs="?")
    for sub in (fix, demo):
        sub.add_argument("--resume")
        sub.add_argument("--review-edits", action="store_true")
        sub.add_argument("--approve", default="")
        sub.add_argument("--reject", default="")
    command = commands.add_parser("inspect")
    command.add_argument("root", type=Path)
    mode = command.add_mutually_exclusive_group(required=True)
    mode.add_argument("--find", help="Offline scripted literal search")
    mode.add_argument("--task", help="Live model inspection task")
    command.add_argument("--model", default=default_model)
    command.add_argument("--indexed", action="store_true")
    command.add_argument("--hybrid", action="store_true", help="Add local MiniLM retrieval")
    command.add_argument("--context-tokens", type=int, default=1200)
    command.add_argument("--locate", action="store_true", help="Select one hybrid definition")
    search = commands.add_parser("index", help="Refresh Python symbols and query the index")
    search.add_argument("root", type=Path)
    search.add_argument(
        "action",
        nargs="?",
        choices=["find_symbol", "find_references", "imports", "dependencies", "dependents"],
    )
    search.add_argument("query", nargs="?")
    command.add_argument("--allow-disclosure", action="store_true")
    for live_command in (command, fix):
        live_command.add_argument(
            "--manage-resources",
            action="store_true",
            help="Preload the selected local Qwen model and release it when finished",
        )
    args = parser.parse_args()
    if getattr(args, "locate", False) and not args.hybrid:
        parser.error("--locate requires --hybrid")
    if getattr(args, "hybrid", False):
        if not (
            args.task
            and args.allow_disclosure
            and args.model.startswith("ollama_chat/")
            and 1 <= args.context_tokens <= 2048
        ):
            parser.error("Hybrid requires an approved local task and 1..2048 context tokens")
        args.indexed = True
    if getattr(args, "manage_resources", False):
        from .resources import managed

        if (
            not args.allow_disclosure
            or not args.model.startswith("ollama_chat/")
            or getattr(args, "find", None)
        ):
            parser.error("Resource management requires an authorized local live task")
        try:
            with managed(args.model, docker=args.command == "fix-shipping"):
                dispatch(parser, args)
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError):
            parser.error("Local resource setup or cleanup failed")
        return
    dispatch(parser, args)


def dispatch(parser: ArgumentParser, args: Namespace) -> None:
    if args.command == "index":
        from .index import Index, Lookup

        try:
            idx = Index.open(args.root)
            hits = (
                idx.lookup(Lookup(action=args.action, query=args.query)) if args.action else []
            )
            print(json.dumps({"stats": idx.stats(), "results": hits}, indent=2))
        except (ValueError, OSError):
            parser.error("Check path, query and index limits")
        return
    if args.command == "history":
        print(json.dumps(Journal().history(args.id), indent=2))
        return
    if args.command in {"demo", "fix-shipping"}:
        if (args.approve or args.reject) and not args.resume:
            parser.error("Supply --resume ID for approval")
        try:
            journal = Journal(resume=args.resume)
        except ValueError as exc:
            parser.error(str(exc))
    if args.command == "fix-shipping":
        from dataclasses import asdict

        from .coding import run
        from .demo import shipping_grade
        from .live import Live

        if (
            not args.allow_disclosure
            or not args.model
            or os.getenv("FORGEAI_LIVE_ENABLED") != "1"
        ):
            parser.error("Require explicit disclosure, model and FORGEAI_LIVE_ENABLED=1")
        try:
            if args.compare:
                from .evaluation import compare

                if args.resume or args.review_edits:
                    parser.error("Comparison requires fresh runs")
                print(
                    json.dumps(
                        compare(
                            args.root,
                            args.model,
                            args.task,
                            tokens=args.tokens,
                            seconds=args.seconds,
                        ),
                        indent=2,
                    )
                )
                return
            provider = Live(
                args.model,
                args.task,
                tokens=args.tokens,
                seconds=args.seconds,
                max_usd=args.max_usd,
                rate=args.usd_per_million,
                disable_thinking=args.model.startswith("ollama_chat/qwen3"),
                coding_index=True,
            )
        except ValueError as exc:
            parser.error(str(exc))
        try:
            report = run(
                args.root,
                provider,
                shipping_grade(),
                seconds=args.seconds,
                steps=20,
                container_seconds=45,
                journal=journal,
                review=args.review_edits,
                approve=args.approve,
                reject=args.reject,
            )
        except ValueError as exc:
            parser.error(str(exc))
        print(
            json.dumps(
                {
                    "model": args.model,
                    "usage": asdict(provider.usage),
                    "provider_error": provider.error,
                    **asdict(report),
                },
                indent=2,
            )
        )
        if report.outcome != "verified":
            raise SystemExit(1)
        return
    if args.command == "demo":
        from dataclasses import asdict

        from .coding import run
        from .demo import shipping_grade, shipping_script

        try:
            report = run(
                args.root,
                shipping_script,
                shipping_grade(),
                journal=journal,
                review=args.review_edits,
                approve=args.approve,
                reject=args.reject,
            )
        except ValueError as exc:
            parser.error(str(exc))
        print(json.dumps({"provider": "scripted", **asdict(report)}, indent=2))
        if report.outcome != "verified":
            raise SystemExit(1)
        return
    if not hasattr(args, "root"):
        parser.print_help()
        return
    from .inspection import inspect_tree, snapshot
    from .providers import live, scripted

    if args.find and len(args.find) <= 120:
        decide = scripted(args.find)
        print("Offline scripted inspection")
    elif args.task and args.model and args.allow_disclosure:
        if not os.getenv("FORGEAI_LIVE_ENABLED") == "1":
            parser.error("Set FORGEAI_LIVE_ENABLED=1 to enable billed requests.")
        if args.model.startswith("ollama_chat/"):
            from .live import Live

            try:
                decide = Live(args.model, args.task, mode="indexed", disable_thinking=True)
            except ValueError as exc:
                parser.error(str(exc))
        else:
            if args.indexed:
                parser.error("Large indexed inspection is local only")
            decide = live(args.model, args.task)
        print("Live model inspection")
    else:
        parser.error(
            "Use --find TEXT (1-120 chars) or --task TASK --model ID --allow-disclosure"
        )
    try:
        if args.indexed or (args.task and args.model.startswith("ollama_chat/")):
            from .index import Index

            idx = (
                Index.open(args.root)
                if args.indexed
                else Index({p: "\n".join(lines) for p, lines in snapshot(args.root).items()})
            )
            if args.hybrid:
                from .hybrid import retrieve

                assert isinstance(decide, Live)
                decide.packet = retrieve(args.root, idx, args.task, args.context_tokens)
                if args.locate:
                    decide.mode = "locate"
            ok, message = inspect_tree(
                {p: s.splitlines() for p, s in idx.files.items()},
                decide,
                index=idx,
                compact=True,
            )
        else:
            ok, message = inspect_tree(snapshot(args.root), decide)
    except (OSError, ValueError, RuntimeError):
        parser.exit(1, "Inspection failed. Check tree size, access and provider setup.\n")
    print(json.dumps(message, ensure_ascii=True))
    if not ok:
        raise SystemExit(1)
