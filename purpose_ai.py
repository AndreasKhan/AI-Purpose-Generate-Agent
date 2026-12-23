#!/usr/bin/env python3
"""PURPOSE.AI: approval-first purpose and goal management server.

Standard-library-only reference implementation. It creates mission drafts,
requires human approval, tracks reported progress, and routes improvements
through a separate approval gate. It does not execute external agent actions.
"""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

DB_PATH = Path(os.environ.get("PURPOSE_AI_DB", "purpose_ai.sqlite3"))
ADMIN_TOKEN = os.environ.get("PURPOSE_AI_ADMIN_TOKEN", "")
HOST = os.environ.get("PURPOSE_AI_HOST", "127.0.0.1")
PORT = int(os.environ.get("PURPOSE_AI_PORT", "8080"))

def now():
    return datetime.now(timezone.utc).isoformat()

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS agents (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, purpose TEXT NOT NULL,
            mission TEXT NOT NULL, goals TEXT NOT NULL, plan TEXT NOT NULL,
            metrics TEXT NOT NULL, status TEXT NOT NULL,
            created_at TEXT NOT NULL, approved_at TEXT, rejected_reason TEXT
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS progress (
            id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, summary TEXT NOT NULL,
            evidence TEXT NOT NULL, created_at TEXT NOT NULL,
            FOREIGN KEY(agent_id) REFERENCES agents(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS proposals (
            id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, proposal TEXT NOT NULL,
            rationale TEXT NOT NULL, status TEXT NOT NULL,
            created_at TEXT NOT NULL, decided_at TEXT,
            FOREIGN KEY(agent_id) REFERENCES agents(id)
        )""")
        c.execute("""CREATE TABLE IF NOT EXISTS audit (
            id TEXT PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL,
            object_type TEXT NOT NULL, object_id TEXT NOT NULL,
            details TEXT NOT NULL, created_at TEXT NOT NULL
        )""")

def audit(actor, action, kind, object_id, details):
    with db() as c:
        c.execute("INSERT INTO audit VALUES(?,?,?,?,?,?,?)",
                  (str(uuid.uuid4()), actor, action, kind, object_id,
                   json.dumps(details), now()))

def json_list(value, field):
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field} must be a non-empty list")
    if any(not isinstance(x, str) or not x.strip() for x in value):
        raise ValueError(f"Every {field} item must be a non-empty string")
    return [x.strip() for x in value]

def draft_agent(data):
    required = ("name", "purpose")
    for field in required:
        if not isinstance(data.get(field), str) or not data[field].strip():
            raise ValueError(f"{field} is required")
    name, purpose = data["name"].strip(), data["purpose"].strip()
    if len(name) > 100 or len(purpose) > 1000:
        raise ValueError("name or purpose is too long")

    # Conservative starter templates. Replace this function with an LLM
    # provider adapter if desired; keep approval and validation outside it.
    mission = f"Help achieve this assigned purpose: {purpose}"
    goals = [
        f"Deliver a clearly defined outcome that supports: {purpose}",
        "Report verifiable progress and identify blockers",
        "Stay within the approved mission and permissions"
    ]
    plan = [
        "Clarify the expected deliverable and acceptance criteria",
        "Propose a small, reversible first task",
        "Submit the task for human authorization before execution",
        "Report results with evidence and unresolved limitations"
    ]
    metrics = [
        "Completion of approved deliverables against acceptance criteria",
        "Evidence quality and accuracy of progress reports",
        "No actions outside the approved scope"
    ]
    return {
        "id": str(uuid.uuid4()), "name": name, "purpose": purpose,
        "mission": mission, "goals": goals, "plan": plan,
        "metrics": metrics, "status": "pending_approval",
        "created_at": now(), "approved_at": None
    }

def row_agent(r):
    if not r: return None
    d = dict(r)
    for k in ("goals", "plan", "metrics"):
        d[k] = json.loads(d[k])
    return d

class Handler(BaseHTTPRequestHandler):
    server_version = "PURPOSE.AI/1.0"

    def log_message(self, fmt, *args):
        print("%s - %s" % (self.address_string(), fmt % args))

    def send_json(self, status, payload):
        raw = json.dumps(payload, indent=2).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def body(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length > 100_000:
            raise ValueError("Request body too large")
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw or b"{}")
        if not isinstance(data, dict):
            raise ValueError("JSON body must be an object")
        return data

    def authorized(self):
        # Local-only mode is convenient for development. Set a strong token
        # before exposing the service beyond localhost.
        if not ADMIN_TOKEN and HOST not in ("127.0.0.1", "localhost", "::1"):
            self.send_json(503, {"error": "Set PURPOSE_AI_ADMIN_TOKEN before network access"})
            return False
        if ADMIN_TOKEN and not secrets.compare_digest(
            self.headers.get("X-Admin-Token", ""), ADMIN_TOKEN
        ):
            self.send_json(401, {"error": "Unauthorized"})
            return False
        return True

    def do_GET(self):
        if not self.authorized(): return
        path = urlparse(self.path).path.rstrip("/")
        if path == "/health":
            return self.send_json(200, {"ok": True, "service": "PURPOSE.AI"})
        if path == "/agents":
            with db() as c:
                rows = c.execute("SELECT * FROM agents ORDER BY created_at DESC").fetchall()
            return self.send_json(200, {"agents": [row_agent(r) for r in rows]})
        if path.startswith("/agents/"):
            parts = path.split("/")
            agent_id = parts[2] if len(parts) > 2 else ""
            with db() as c:
                r = c.execute("SELECT * FROM agents WHERE id=?", (agent_id,)).fetchone()
                if not r: return self.send_json(404, {"error": "Agent not found"})
                p = c.execute("SELECT * FROM progress WHERE agent_id=? ORDER BY created_at",
                              (agent_id,)).fetchall()
                q = c.execute("SELECT * FROM proposals WHERE agent_id=? ORDER BY created_at",
                              (agent_id,)).fetchall()
            return self.send_json(200, {
                "agent": row_agent(r),
                "progress": [dict(x) for x in p],
                "proposals": [dict(x) for x in q]
            })
        if path == "/audit":
            with db() as c:
                rows = c.execute("SELECT * FROM audit ORDER BY created_at DESC LIMIT 200").fetchall()
            return self.send_json(200, {"events": [dict(x) for x in rows]})
        return self.send_json(404, {"error": "Not found"})

    def do_POST(self):
        if not self.authorized(): return
        path = urlparse(self.path).path.rstrip("/")
        try:
            data = self.body()
            if path == "/agents":
                a = draft_agent(data)
                with db() as c:
                    c.execute("INSERT INTO agents VALUES(?,?,?,?,?,?,?,?,?,?,?)", (
                        a["id"], a["name"], a["purpose"], a["mission"],
                        json.dumps(a["goals"]), json.dumps(a["plan"]),
                        json.dumps(a["metrics"]), a["status"], a["created_at"],
                        None, None))
                audit("system", "agent_drafted", "agent", a["id"], {"name": a["name"]})
                return self.send_json(201, {"agent": a, "message": "Awaiting human approval"})
            parts = path.split("/")
            if len(parts) < 4 or parts[1] != "agents":
                return self.send_json(404, {"error": "Not found"})
            aid, action = parts[2], parts[3]
            with db() as c:
                r = c.execute("SELECT * FROM agents WHERE id=?", (aid,)).fetchone()
            if not r: return self.send_json(404, {"error": "Agent not found"})

            if action == "approve":
                if r["status"] != "pending_approval":
                    return self.send_json(409, {"error": "Only pending drafts can be approved"})
                with db() as c:
                    c.execute("UPDATE agents SET status='active', approved_at=? WHERE id=?",
                              (now(), aid))
                audit("human", "agent_approved", "agent", aid, {})
                return self.send_json(200, {"ok": True, "status": "active"})
            if action == "reject":
                reason = str(data.get("reason", "No reason supplied"))[:1000]
                if r["status"] != "pending_approval":
                    return self.send_json(409, {"error": "Only pending drafts can be rejected"})
                with db() as c:
                    c.execute("UPDATE agents SET status='rejected', rejected_reason=? WHERE id=?",
                              (reason, aid))
                audit("human", "agent_rejected", "agent", aid, {"reason": reason})
                return self.send_json(200, {"ok": True, "status": "rejected"})
            if action == "progress":
                if r["status"] != "active":
                    return self.send_json(409, {"error": "Progress can only be reported for active agents"})
                summary = data.get("summary")
                if not isinstance(summary, str) or not summary.strip():
                    raise ValueError("summary is required")
                evidence = data.get("evidence", "")
                if not isinstance(evidence, str): raise ValueError("evidence must be text")
                pid = str(uuid.uuid4())
                with db() as c:
                    c.execute("INSERT INTO progress VALUES(?,?,?,?,?)",
                              (pid, aid, summary[:3000], evidence[:5000], now()))
                audit("agent_report", "progress_reported", "agent", aid, {"progress_id": pid})
                return self.send_json(201, {"ok": True, "progress_id": pid})
            if action == "proposals":
                if r["status"] != "active":
                    return self.send_json(409, {"error": "Only active agents can propose changes"})
                proposal, rationale = data.get("proposal"), data.get("rationale")
                if not isinstance(proposal, str) or not proposal.strip():
                    raise ValueError("proposal is required")
                if not isinstance(rationale, str) or not rationale.strip():
                    raise ValueError("rationale is required")
                qid = str(uuid.uuid4())
                with db() as c:
                    c.execute("INSERT INTO proposals VALUES(?,?,?,?,?,?,?)",
                              (qid, aid, proposal[:3000], rationale[:3000],
                               "pending_approval", now(), None))
                audit("system", "improvement_proposed", "proposal", qid, {"agent_id": aid})
                return self.send_json(201, {"proposal_id": qid, "status": "pending_approval"})
            if action == "proposal-decision":
                qid, decision = data.get("proposal_id"), data.get("decision")
                if decision not in ("approve", "reject") or not isinstance(qid, str):
                    raise ValueError("proposal_id and decision=approve|reject are required")
                with db() as c:
                    q = c.execute("SELECT * FROM proposals WHERE id=? AND agent_id=?",
                                  (qid, aid)).fetchone()
                    if not q: return self.send_json(404, {"error": "Proposal not found"})
                    if q["status"] != "pending_approval":
                        return self.send_json(409, {"error": "Proposal already decided"})
                    status = "approved" if decision == "approve" else "rejected"
                    c.execute("UPDATE proposals SET status=?, decided_at=? WHERE id=?",
                              (status, now(), qid))
                audit("human", "proposal_" + decision, "proposal", qid, {"agent_id": aid})
                return self.send_json(200, {"ok": True, "status": status,
                                            "note": "Approval records authorization only; it does not execute changes."})
            return self.send_json(404, {"error": "Unknown action"})
        except (ValueError, json.JSONDecodeError) as e:
            return self.send_json(400, {"error": str(e)})
        except Exception as e:
            return self.send_json(500, {"error": "Internal server error", "detail": str(e)})

def main():
    init_db()
    httpd = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"PURPOSE.AI listening at http://{HOST}:{PORT}")
    if not ADMIN_TOKEN:
        print("Development mode: no admin token. Keep bound to localhost.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping PURPOSE.AI")
    finally:
        httpd.server_close()

if __name__ == "__main__":
    main()
