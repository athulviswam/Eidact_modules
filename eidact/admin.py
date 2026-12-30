"""Admin commands, for the person running the server.

    python -m eidact.admin create-client  <slug> "<Client name>"
    python -m eidact.admin create-user    <slug> <email> "<Name>" <role> [--store S01]
    python -m eidact.admin reset-password <email>
    python -m eidact.admin deactivate     <email>
    python -m eidact.admin list
    python -m eidact.admin load-demo-files <slug>      copy the demo Excel files in and queue a build
    python -m eidact.admin build          <slug>       queue a build now

Roles: planner, manager, store_manager, viewer, admin.
New users get a temporary password, printed once, and must change it when
they first sign in.
"""
import argparse

from . import auth, jobs, tenants
from .pg import migrate, one, q, tx


def main():
    p = argparse.ArgumentParser(prog="python -m eidact.admin", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("create-client"); s.add_argument("slug"); s.add_argument("name")
    s = sub.add_parser("create-user"); s.add_argument("slug"); s.add_argument("email"); s.add_argument("name"); s.add_argument("role")
    s.add_argument("--store")
    s = sub.add_parser("reset-password"); s.add_argument("email")
    s = sub.add_parser("deactivate"); s.add_argument("email")
    sub.add_parser("list")
    s = sub.add_parser("load-demo-files"); s.add_argument("slug")
    s = sub.add_parser("build"); s.add_argument("slug")
    a = p.parse_args()
    migrate()

    def tenant(slug):
        with tx() as c:
            t = one(c, "SELECT * FROM tenant WHERE slug = %s", [slug])
        if not t:
            raise SystemExit(f"No client called '{slug}'. Create it with: create-client {slug} \"Name\"")
        return t

    if a.cmd == "create-client":
        t = tenants.create_tenant(a.slug, a.name)
        print(f"Created client {t['slug']} ({t['name']}). Next: create-user {t['slug']} you@company.com \"Your name\" admin")
    elif a.cmd == "create-user":
        t = tenant(a.slug)
        u, temp = auth.create_user(t["id"], a.email, a.name, a.role, a.store)
        print(f"Created {u['email']} ({u['role']}) for {t['name']}.\nTemporary password: {temp}\n"
              "They'll be asked to choose their own password when they first sign in.")
    elif a.cmd == "reset-password":
        u = auth.get_user(a.email)
        if not u:
            raise SystemExit("No active user with that email")
        temp = auth.new_password()
        auth.set_password(u.id, temp, must_change=True)
        print(f"New temporary password for {u.email}: {temp}\nTheir other sessions were signed out.")
    elif a.cmd == "deactivate":
        with tx() as c:
            r = one(c, "UPDATE app_user SET active = FALSE WHERE email = %s RETURNING id", [a.email.lower()])
            if r:
                c.execute("DELETE FROM session WHERE user_id = %s", [r["id"]])
        print("Deactivated and signed out." if r else "No user with that email.")
    elif a.cmd == "list":
        with tx() as c:
            for t in q(c, "SELECT * FROM tenant ORDER BY id"):
                print(f"\n{t['slug']}  {t['name']}{'' if t['active'] else '  (inactive)'}")
                for u in q(c, "SELECT * FROM app_user WHERE tenant_id = %s ORDER BY role, email", [t["id"]]):
                    print(f"   {u['email']:34s} {u['role']:14s} {u['store_code'] or '':5s} {'active' if u['active'] else 'off'}")
    elif a.cmd == "load-demo-files":
        t = tenant(a.slug)
        tenants.copy_demo_files(t["slug"], t["id"])
        j = jobs.enqueue(t["id"], "demo files")
        print(f"Copied the demo files. Build job {j['id']} is {j['status']}; the worker picks it up within seconds.")
    elif a.cmd == "build":
        t = tenant(a.slug)
        j = jobs.enqueue(t["id"], "manual")
        print(f"Build job {j['id']} is {j['status']}.")


if __name__ == "__main__":
    main()
