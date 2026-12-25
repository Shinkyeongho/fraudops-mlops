"""Run the team integration API against temporary SQLite or existing MySQL."""

import argparse
import os
from decimal import Decimal
from getpass import getpass
from ipaddress import IPv4Address, ip_network
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

from backend.admin.sessions import AdminSessions
from backend.db.engine import mysql_engine
from backend.db.payments import Store
from backend.db.tables import schema
from backend.main import create_app
from backend.serving.scoring import DemoScorer, MLflowScorer

LAN_NETWORKS = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
BUNDLE_VERSION = "1"
WARMUP_PAYMENT = (Decimal("1"), {"TransactionDT": 9003825, "card1": 3154})


def read_arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8010)
    parser.add_argument("--lan-host", type=IPv4Address)
    scorer_options = parser.add_mutually_exclusive_group()
    scorer_options.add_argument("--model-bundle", type=Path, help="Local V1 handover bundle")
    scorer_options.add_argument("--mock-score", action="store_true", help="Use the amount as a test risk score")
    parser.add_argument("--frontend-origin", action="append", default=[])
    parser.add_argument("--mysql", action="store_true", help="Use the existing fraudops MySQL schema")
    args = parser.parse_args()

    if not os.getenv("FRAUDOPS_PG_KEY"):
        parser.error("Set FRAUDOPS_PG_KEY to a test key.")
    if args.lan_host is None:
        if not os.getenv("FRAUDOPS_ADMIN_KEY"):
            parser.error("Set FRAUDOPS_ADMIN_KEY to a local test key.")
        if args.model_bundle is not None:
            parser.error("--model-bundle requires --lan-host.")
        if args.mysql:
            parser.error("--mysql requires --lan-host.")
    else:
        if not any(args.lan_host in ip_network(network) for network in LAN_NETWORKS):
            parser.error("--lan-host must be a private LAN IPv4 address.")
        if not args.mock_score and args.model_bundle is None:
            parser.error("--lan-host requires --model-bundle or --mock-score.")
    if args.mock_score and args.mysql:
        parser.error("Mock scoring must use the temporary transaction database.")
    return parser, args


def prepare_database(engine, use_mysql):
    if use_mysql:
        with engine.connect() as connection:
            connection.execute(text("SELECT transaction_id, model_features FROM transactions LIMIT 0"))
    else:
        schema.create_all(engine)


def lan_sessions(parser, host, args):
    password = os.environ.pop("FRAUDOPS_LAN_ADMIN_PASSWORD", None) or getpass("LAN test admin password: ")
    if not password:
        parser.error("Provide a password for the LAN test admin.")
    origins = {f"http://{host}:{args.port}", "http://localhost:5173", "http://127.0.0.1:5173", *args.frontend_origin}
    return AdminSessions(os.getenv("FRAUDOPS_LAN_ADMIN_USERNAME", "fraudops"), password,
                         origins=origins, secure_cookie=False)


def bundle_scorer(parser, bundle):
    model_files = list((bundle / "mlflow" / "artifacts" / "models").glob("*/artifacts/MLmodel"))
    if len(model_files) != 1:
        parser.error("Expected exactly one model in the local V1 handover bundle.")
    return MLflowScorer(None, bundle / "artifacts" / "models", timeout=20,
                        pinned_version=BUNDLE_VERSION, model_uri=str(model_files[0].parent))


def check_bundle(parser, scorer):
    scorer.load()
    warmup = scorer.score(*WARMUP_PAYMENT)
    if warmup.value is None or warmup.version != BUNDLE_VERSION:
        parser.error(f"V1 startup check failed: {warmup.reason} ({warmup.version})")


def main() -> None:
    parser, args = read_arguments()
    os.environ.setdefault("FRAUDOPS_AUTH_METHOD", "PASS_MOCK")
    host = str(args.lan_host) if args.lan_host else "127.0.0.1"
    with TemporaryDirectory(prefix="fraudops-", ignore_cleanup_errors=True) as workdir:
        database = Path(workdir) / "demo.sqlite3"
        engine = mysql_engine() if args.mysql else create_engine(URL.create("sqlite", database=str(database)))
        scorer = DemoScorer()
        try:
            prepare_database(engine, args.mysql)
            admin_sessions = lan_sessions(parser, host, args) if args.lan_host is not None else None
            if args.model_bundle is not None:
                scorer = bundle_scorer(parser, args.model_bundle.resolve())
                check_bundle(parser, scorer)
            app = create_app(store=Store(engine), scorer=scorer, admin_sessions=admin_sessions)
            uvicorn.run(app, host=host, port=args.port, proxy_headers=False)
        finally:
            if isinstance(scorer, MLflowScorer):
                scorer.close()
            engine.dispose()


if __name__ == "__main__":
    main()
