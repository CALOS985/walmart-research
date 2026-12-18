"""Explicit operator commands; credentials are never embedded in the package."""
import argparse
import getpass
import os
import secrets
import uuid

from sqlalchemy import delete, select, update

from . import auth, database as db, research as r


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["init-db", "create-admin", "reset-password", "schema-sql"])
    parser.add_argument("--username")
    args = parser.parse_args()
    if args.command == "schema-sql":
        from sqlalchemy.dialects.postgresql import dialect
        from sqlalchemy.schema import CreateIndex, CreateTable
        print("-- PostgreSQL schema revision 1, generated from service/database.py\nBEGIN;")
        for table in db.metadata.sorted_tables:
            print(str(CreateTable(table).compile(dialect=dialect()))+";")
            for index in table.indexes:
                print(str(CreateIndex(index).compile(dialect=dialect()))+";")
        print("INSERT INTO schema_revisions(version) VALUES (1);\nINSERT INTO worker_state(id,heartbeat) VALUES (1,0);\nCOMMIT;")
        return
    engine = db.make_engine(db.DATABASE_URL)
    db.initialize(engine)
    if args.command == "init-db":
        print("数据库结构已初始化（revision 1）。")
        return
    normalize_name = auth.new_username if args.command == "create-admin" else auth.username
    name = normalize_name(args.username or input("管理员账号: "))
    password = getpass.getpass("密码（12–128 字符）: ")
    encoded = auth.hash_password(password)
    if password != getpass.getpass("再次输入密码: "):
        raise SystemExit("两次密码不同，未修改。")
    with engine.begin() as c:
        old = c.execute(select(db.users).where(db.users.c.username == name)).mappings().first()
        if args.command == "create-admin":
            if old:
                raise SystemExit("账号已存在。")
            uid = str(uuid.uuid4())
            c.execute(db.users.insert().values(id=uid, username=name, password_hash=encoded,
                role="admin", enabled=True, created_at=auth.now(), settings=r.DEFAULTS))
            auth.record(c, None, uid, "admin_created_by_operator")
        else:
            if not old:
                raise SystemExit("账号不存在。")
            c.execute(update(db.users).where(db.users.c.id == old["id"]).values(password_hash=encoded))
            c.execute(delete(db.sessions).where(db.sessions.c.user_id == old["id"]))
            auth.record(c, None, old["id"], "password_reset_by_operator")
    print("操作完成。密码未写入配置文件。")


if __name__ == "__main__":
    main()
