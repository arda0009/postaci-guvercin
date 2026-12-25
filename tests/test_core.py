"""Automated tests for Postacı Güvercin storage, rules, MIME parsing, UI IDs, and HTTP API."""

from __future__ import annotations

import datetime
import json
import re
import sys
import tempfile
import unittest
import urllib.request
from email.message import EmailMessage
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core.mail_client import parse_raw_email
from core.rules import is_quiet_hours, match_rules
from core.server import start_server
from core.storage import Storage, protect_secret, unprotect_secret
from core.watcher import MailWatcher


class PostaciTests(unittest.TestCase):
    def test_dpapi_roundtrip(self) -> None:
        secret = "abcd efgh ijkl mnop"
        token = protect_secret(secret)
        self.assertNotEqual(token, secret)
        self.assertEqual(unprotect_secret(token), secret)

    def test_rule_matching_and_quiet_hours(self) -> None:
        rules = [
            {
                "id": 1,
                "name": "Okul Staj",
                "sender_pattern": "@subu.edu.tr",
                "subject_keywords": "staj, İME, kabul",
                "exclude_keywords": "bülten",
                "priority": "critical",
                "enabled": 1,
                "expires_at": None,
            }
        ]
        hit = match_rules(rules, "Öğrenci İşleri", "duyuru@subu.edu.tr", "İME Staj Onayı Hakkında", "Tebrikler")
        self.assertIsNotNone(hit)
        self.assertEqual(hit["name"], "Okul Staj")

        excluded = match_rules(rules, "Duyuru", "duyuru@subu.edu.tr", "Haftalık staj bülten yayını", "")
        self.assertIsNone(excluded)

        other_sender = match_rules(rules, "Spam", "promo@shop.com", "İME indirimi", "")
        self.assertIsNone(other_sender)

        s = {"quiet_enabled": True, "quiet_start": "23:00", "quiet_end": "08:00"}
        self.assertTrue(is_quiet_hours(s, datetime.datetime(2026, 12, 25, 2, 15)))
        self.assertFalse(is_quiet_hours(s, datetime.datetime(2026, 12, 25, 14, 0)))

    def test_mime_parsing_turkish(self) -> None:
        msg = EmailMessage()
        msg["From"] = "Arda İK <ik@teknofirma.com.tr>"
        msg["Subject"] = "Teknik Mülakat Davetiniz"
        msg["Message-ID"] = "<abc123@teknofirma.com.tr>"
        msg.set_content("Merhaba Arda, yarın saat 14:00 için görüşmeye bekliyoruz.", charset="utf-8")

        parsed = parse_raw_email(42, msg.as_bytes())
        self.assertEqual(parsed["uid"], 42)
        self.assertEqual(parsed["sender_email"], "ik@teknofirma.com.tr")
        self.assertIn("Mülakat", parsed["subject"])
        self.assertIn("yarın saat 14:00", parsed["snippet"])

    def test_storage_and_oneshot_and_api(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "test_pg.db"
            storage = Storage(db_path=db)
            rid = storage.add_rule(
                {
                    "name": "Tek Seferlik Firma",
                    "sender_pattern": "hr@acme.com",
                    "subject_keywords": "teklif",
                    "priority": "critical",
                    "one_shot": True,
                    "watch_days": 7,
                }
            )
            storage.record_rule_hit(rid, disable_if_oneshot=True)
            r = [x for x in storage.list_rules() if x["id"] == rid][0]
            self.assertEqual(r["enabled"], 0)
            self.assertEqual(r["hit_count"], 1)

            watcher = MailWatcher(storage=storage)
            httpd, port = start_server(ROOT / "ui", storage=storage, watcher=watcher)
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                with opener.open(f"http://127.0.0.1:{port}/") as resp:
                    self.assertEqual(resp.status, 200)
                with opener.open(f"http://127.0.0.1:{port}/api/rules") as resp:
                    data = json.loads(resp.read())
                    self.assertTrue(data["ok"])
                    self.assertGreaterEqual(len(data["rules"]), 2)

                sim_req = urllib.request.Request(
                    f"http://127.0.0.1:{port}/api/rules/test",
                    data=json.dumps({"sender_email": "ik@x.com", "subject": "Mülakat daveti"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with opener.open(sim_req) as resp:
                    sim = json.loads(resp.read())
                    self.assertIsNotNone(sim["matched"])
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_ui_dom_ids_match(self) -> None:
        html = (ROOT / "ui" / "index.html").read_text("utf-8")
        js = (ROOT / "ui" / "app.js").read_text("utf-8")
        ids = sorted(set(re.findall(r'el\("([^"]+)"\)', js)))
        missing = [i for i in ids if f'id="{i}"' not in html]
        self.assertEqual(missing, [])
        self.assertGreater(len(ids), 25)


if __name__ == "__main__":
    unittest.main()
