"""Local operator command. Applies only to an existing account."""
import argparse

from services import connect
from fastapi import HTTPException
from roles import change_role


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("role",choices=["maintainer","creator"])
    args=parser.parse_args()
    address=input("已注册账号的邮箱 > ").strip().lower()
    with connect() as db:
        target=db.execute("SELECT id FROM users WHERE email=%s",(address,)).fetchone()
        if not target:
            raise SystemExit("找不到该账号。请先在此站注册。")
        try:
            change_role(db,target["id"],args.role,"本机授权命令")
        except HTTPException as error:
            raise SystemExit(error.detail) from None
    print("角色已更新，请重新登录。")
