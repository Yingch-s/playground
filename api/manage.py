"""Local operator command. Applies only to an existing account."""
import argparse

from services import connect


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("role",choices=["maintainer","creator"])
    args=parser.parse_args()
    address=input("已注册账号的邮箱 > ").strip().lower()
    with connect() as db:
        target=db.execute("UPDATE users SET role=%s WHERE email=%s RETURNING id",
                          (args.role,address)).fetchone()
        if not target:
            raise SystemExit("找不到该账号。请先在此站注册。")
        db.execute("DELETE FROM sessions WHERE user_id=%s",(target["id"],))
        db.execute("""INSERT INTO maintenance_log(actor,action,reason)
                   VALUES (%s,'role','本机操作员更新该账号角色 ' || %s::text)""",(target["id"],args.role))
    print("角色已更新，请重新登录。")
