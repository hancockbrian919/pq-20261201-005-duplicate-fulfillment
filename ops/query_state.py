#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只读核对本次演练库的最终状态（以 immutable/ro 方式打开 SQLite）。"""
import json
import sqlite3
from pathlib import Path

DB = Path("/workspace/ops/dup-merge/desk/ledger.sqlite")
con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
con.row_factory = sqlite3.Row

TABLES = ["members", "shops", "policies", "deliveries", "delivery_corrections",
          "reviews", "assessments", "cases", "case_reviews", "case_evidence",
          "case_rulings", "appeals", "effects", "score_events", "releases",
          "source_streams", "source_versions", "source_imports", "source_reviews",
          "source_deliveries", "notices", "acknowledgments", "journal"]
print("== 表计数（原始记录保留证据） ==")
for t in TABLES:
    print(f"{t:22s} {con.execute(f'SELECT COUNT(*) FROM {t}').fetchone()[0]}")

print("\n== 来源流与认证来件 ==")
for r in con.execute("SELECT id,owner,kind,shop,created,closed FROM source_streams ORDER BY id"):
    print(dict(r))
for r in con.execute("SELECT stream,seq,edition,digest,received,occasion FROM source_imports ORDER BY stream,seq"):
    d = dict(r)
    d["digest"] = d["digest"][:20] + "…"
    print(d)

print("\n== 履约凭据与更正链 ==")
for r in con.execute("""SELECT d.id,d.customer,d.service,d.completed,d.state,d.source,
  (SELECT GROUP_CONCAT(id||':'||state) FROM delivery_corrections c WHERE c.delivery=d.id) AS corrections
  FROM deliveries d ORDER BY d.id"""):
    print(dict(r))

print("\n== 评价原始记录 ==")
for r in con.execute("SELECT id,shop,delivery,customer,service,stars,observed,recorded,origin,fingerprint FROM reviews ORDER BY id"):
    d = dict(r); d["fingerprint"] = d["fingerprint"][:16] + "…"
    print(d)

print("\n== 案件 / 证据 / 裁决 / 申诉 ==")
for r in con.execute("SELECT id,status,opened_by,policy,opened,closed FROM cases ORDER BY id"):
    print("CASE", dict(r))
for r in con.execute("SELECT case_id,review,disposition,assessment FROM case_reviews ORDER BY case_id,review"):
    print("  CR", dict(r))
for r in con.execute("SELECT id,case_id,review,author,kind,digest,withdrawn FROM case_evidence ORDER BY id"):
    d = dict(r); d["digest"] = d["digest"][:16] + "…"
    print("  EV", d)
for r in con.execute("SELECT case_id,decided_by,decided,digest FROM case_rulings ORDER BY case_id"):
    d = dict(r); d["digest"] = d["digest"][:20] + "…"
    print("  RULING", d)
for r in con.execute("SELECT id,case_id,review,opened_by,state,decision,decided_by,opened,decided FROM appeals ORDER BY id"):
    print("  APPEAL", dict(r))

print("\n== effects 当前影响 ==")
for r in con.execute("SELECT review,weight,stars,reason,version,changed,policy FROM effects ORDER BY review"):
    print(dict(r))

print("\n== score_events 不可变变化序列 ==")
for r in con.execute("""
  SELECT seq,review,before_weight AS b,after_weight AS a,stars,reason,version,policy,recorded
  FROM score_events ORDER BY seq"""):
    print(dict(r))

print("\n== releases 发布链 ==")
for r in con.execute("SELECT id,shop,prior,cursor,recorded,digest FROM releases ORDER BY cursor"):
    d = dict(r)
    d["digest"] = d["digest"][:24] + "…"
    d["prior"] = (d["prior"][:24] + "…") if d["prior"] else None
    print(d)

print("\n== notices / acks ==")
for r in con.execute("SELECT id,shop,release,old_release,actor,digest FROM notices ORDER BY id"):
    d = dict(r); d["digest"] = d["digest"][:16] + "…"
    print(d)
for r in con.execute("SELECT notice,recipient,at FROM acknowledgments ORDER BY notice"):
    print("  ACK", dict(r))

print("\n== 来源归属桥接 ==")
for r in con.execute("""SELECT q.id AS review, sr.stream AS review_stream, sr.seq AS review_seq,
  sd.stream AS delivery_stream, sd.seq AS delivery_seq, q.delivery
  FROM reviews q
  LEFT JOIN source_reviews sr ON sr.review=q.id
  LEFT JOIN source_deliveries sd ON sd.delivery=q.delivery
  ORDER BY q.id"""):
    print(dict(r))

con.close()
