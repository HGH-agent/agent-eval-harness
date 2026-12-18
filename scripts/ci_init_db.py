#!/usr/bin/env python3
"""CI / 离线环境初始化数据库：应用 db/01_tables.sql + 导入 db/ci_seed.sql 合成种子数据。

连接参数取环境变量 PG_HOST / PG_PORT / PG_DB / PG_USER / PG_PASSWORD（默认 127.0.0.1:5432/biz_agent/biz_app）。
用法：uv run --no-sync python scripts/ci_init_db.py
"""
import os
import sys
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parent.parent


def _apply(conn, sql_path: Path, *, drop_first: bool = False) -> int:
    raw = sql_path.read_text(encoding="utf-8")
    body = "\n".join(line for line in raw.splitlines() if not line.strip().startswith("--"))
    stmts = [s.strip() for s in body.split(";") if s.strip()]
    with conn.cursor() as cur:
        if drop_first:
            cur.execute(
                "DROP TABLE IF EXISTS order_reviews, order_payments, order_items, orders, products, "
                "category_translation, sellers, customers, geolocation CASCADE"
            )
        for stmt in stmts:
            cur.execute(stmt)
    return len(stmts)


def _dotenv() -> dict:
    path = ROOT / ".env"
    env = {}
    if path.exists():
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    return env


def main() -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    dotenv = _dotenv()

    def env(key: str, default: str = "") -> str:
        return os.getenv(key) or dotenv.get(key) or default

    host = env("PG_HOST", "127.0.0.1")
    if host == "localhost":
        host = "127.0.0.1"
    conn = psycopg.connect(
        host=host,
        port=int(env("PG_PORT", "5432")),
        dbname=env("PG_DB", "biz_agent"),
        user=env("PG_USER", "biz_app"),
        password=env("PG_PASSWORD", ""),
        autocommit=True,
    )
    try:
        n1 = _apply(conn, ROOT / "db" / "01_tables.sql", drop_first=True)
        n2 = _apply(conn, ROOT / "db" / "ci_seed.sql")
        with conn.cursor() as cur:
            cur.execute("SELECT count(*) FROM orders")
            orders = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM order_items")
            items = cur.fetchone()[0]
        print(f"[ci_init_db] schema stmts={n1}, seed stmts={n2}, orders={orders}, order_items={items}")
        print("CI INIT DB OK")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
