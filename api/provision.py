"""One-time local setup for a new review desk or a first quota cutover.

Run from the API container. Never pass account identifiers or passwords as process arguments.
"""
import argparse
from getpass import getpass
import sys
from uuid import uuid4

from fastapi import HTTPException
from auth import Credentials, PASSWORDS
from services import connect


def first_admin(db, address, password):
    if not 20 <= len(password) <= 128 or password.strip() != password:
        raise ValueError("请提供独立生成的 20 至 128 位随机密码。")
    email = Credentials(email=address, password=password).address()
    encoded = PASSWORDS.hash(password)
    db.execute("SELECT pg_advisory_xact_lock(712405)")
    if db.execute("SELECT 1 FROM users WHERE role='maintainer'").fetchone():
        raise ValueError("已有管理员。请由现有管理员授权其他账号。")
    user = db.execute("""INSERT INTO users(email,password_hash,display_name,role)
       VALUES (%s,%s,'平台维护','maintainer') ON CONFLICT DO NOTHING RETURNING id""",
       (email, encoded)).fetchone()
    if not user:
        raise ValueError("该地址已注册，不能接管已有账号。")
    db.execute("""INSERT INTO maintenance_log(actor,action,reason)
               VALUES (%s,'role','本机操作员创建独立首位管理员')""", (user["id"],))
    return user["id"]


def initial_credits(db, address, existing, daily, requests):
    from quota import Limits, Policy, balance, policy, policy_fields, record, summary

    # Block concurrent registration until the existing cohort and the new default are committed.
    db.execute("SELECT pg_advisory_xact_lock(712405)")
    db.execute("LOCK TABLE users IN SHARE ROW EXCLUSIVE MODE")
    admin = db.execute("SELECT id FROM users WHERE email=%s AND role='maintainer'",
                       (address.strip().lower(),)).fetchone()
    if not admin:
        raise ValueError("请指定首位管理员的已注册账号。")
    settings = policy(db, exclusive=True)
    if settings["revision"] or settings["default_daily"] is not None or settings["model_limit"] is not None \
            or db.execute("SELECT 1 FROM users WHERE limit_revision<>0 OR daily_limit IS NOT NULL").fetchone() \
            or db.execute("SELECT 1 FROM quota_changes").fetchone():
        raise ValueError("额度已经配置过。后续请在维护台调整，不会重新划分账号。")
    rows = db.execute("SELECT * FROM account_balance ORDER BY id").fetchall()
    reason = "本机操作员首次配置创作额度"
    setup = Policy(request_id=uuid4(), revision=0, reason=reason, paused=settings["paused"],
                   default_daily=daily, model_limit=requests)
    db.execute("UPDATE generation_policy SET default_daily=%s,model_limit=%s,revision=1",
               (setup.default_daily, setup.model_limit))
    record(db, setup, admin["id"], policy_fields(settings), policy_fields(policy(db)))
    for account in rows:
        limits = Limits(request_id=uuid4(), revision=0, reason=reason, target=account["id"],
                        daily_limit=existing, paused=account["paused"])
        db.execute("UPDATE users SET daily_limit=%s,limit_revision=1 WHERE id=%s",
                   (limits.daily_limit, limits.target))
        record(db, limits, admin["id"], summary(account), summary(balance(db, limits.target)))
    return len(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("first-admin")
    create.add_argument("--password-stdin", action="store_true")
    config = sub.add_parser("initial-credits")
    config.add_argument("--existing", required=True, type=int)
    config.add_argument("--daily", required=True, type=int)
    group = config.add_mutually_exclusive_group(required=True)
    group.add_argument("--model-limit", type=int)
    group.add_argument("--no-model-limit", action="store_true")
    args = parser.parse_args()
    address = input("首位管理员邮箱 > ").strip()
    try:
        if args.command == "first-admin":
            if args.password_stdin:
                if sys.stdin.isatty():
                    raise ValueError("交互式终端请省略 --password-stdin。")
                password = input().removesuffix("\r")
            else:
                if not sys.stdin.isatty():
                    raise ValueError("请使用交互式终端或受保护的输入管道。")
                password = getpass("独立的随机密码 > ")
                if password != getpass("确认密码 > "):
                    raise ValueError("两次密码不一致。")
            with connect() as db:
                first_admin(db, address, password)
            print("首位管理员已创建，请通过登录页验证。")
        else:
            if not (0 <= args.existing <= 10000 and 0 <= args.daily <= 10000
                    and (args.model_limit is None or 0 <= args.model_limit <= 1000000)):
                raise ValueError("额度超出允许范围。")
            with connect() as db:
                count = initial_credits(db, address, args.existing, args.daily, args.model_limit)
            print(f"已初始化 {count} 个已有账号，新账号使用默认额度。")
    except HTTPException as e:
        raise SystemExit(e.detail) from None
    except ValueError as e:
        raise SystemExit(str(e)) from None
    except Exception:
        raise SystemExit("配置失败，事务已回滚。请核对数据库及迁移状态。") from None


if __name__ == "__main__":
    main()
