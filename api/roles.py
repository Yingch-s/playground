"""Manage existing accounts only. Serialize changes to the last maintainer."""
from fastapi import HTTPException


def change_role(db, target, role, reason, actor=None):
    db.execute("SELECT pg_advisory_xact_lock(712405)")
    if actor:
        row=db.execute("SELECT role FROM users WHERE id=%s FOR SHARE",(actor,)).fetchone()
        if not row or row["role"]!="maintainer" or target==actor:
            raise HTTPException(403,"不能修改自己的权限，请由另一位管理员操作。")
    row=db.execute("SELECT role FROM users WHERE id=%s FOR UPDATE",(target,)).fetchone()
    if not row:
        raise HTTPException(404,"账号不存在。")
    if row["role"]==role:
        raise HTTPException(409,"角色已更新，请刷新账号列表。")
    if role=="creator" and not db.execute(
            "SELECT 1 FROM users WHERE role='maintainer' AND id<>%s",(target,)).fetchone():
        raise HTTPException(409,"请至少保留一位管理员。")
    db.execute("UPDATE users SET role=%s WHERE id=%s",(role,target))
    if role=="creator":
        disabled=db.execute("""UPDATE publication_policy SET enabled_by=NULL,revision=revision+1
                         WHERE enabled_by=%s RETURNING revision""",(target,)).fetchone()
        if disabled:
            db.execute("""INSERT INTO maintenance_log(actor,action,reason)
                VALUES (%s,'review_policy',%s)""",
                (actor or target, f"原设置人已撤权，恢复人工审核 · 规则 {disabled['revision']}"))
    db.execute("DELETE FROM sessions WHERE user_id=%s",(target,))
    via="管理员" if actor else "本机操作员"
    label={"creator":"创作者","maintainer":"管理员"}
    db.execute("""INSERT INTO maintenance_log(actor,action,reason,target_user_id)
               VALUES (%s,'role',%s,%s)""",
               (actor or target, f"{via}调整 {str(target)[:8]} · {label[row['role']]} → {label[role]} · {reason}",target))
    return {"ok":True}


def actor_lock(db, user):
    role = db.execute("SELECT role FROM users WHERE id=%s FOR SHARE", (user["id"],)).fetchone()
    if not role or role["role"] != "maintainer":
        raise HTTPException(403, "管理权限已变更，请重新登录。")
