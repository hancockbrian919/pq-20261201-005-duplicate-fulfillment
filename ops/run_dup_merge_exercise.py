#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
合成场景实操驱动（只通过项目自带 CLI 办理，不直接 import reviewguard）。

剧情：
  两个本地 HMAC 认证来源 alpha / beta（各含 delivery 与 review 两条受控流）
  真实接收 6 条合成评价并发布基线评分；其中 rv-dup-alpha / rv-dup-beta
  是同一实际履约 F-7781 的两条凭据（编号、确认时点不同）。
  随后登记独立对账合并（REC-MERGE-01）：alpha 侧先裁决排除并发布；
  beta 侧裁决排除后商家申诉待决，并登记凭据合并更正（revoked）。
  再登记第二次更正（REC-CORRECT-02：两次分别履约的可靠证据），
  beta 待决申诉与 alpha 新提申诉分别由独立复核人 reinstate，
  原裁决与原发布一律不改写，最后发布恢复件并做全套独立核验。

产物：
  inputs/   每个 CLI 调用的真实输入 JSON
  out/      使用 --output 写出的只读结果（项目自身生成，0600）
  dossiers/ 合并与更正两份独立对账材料
  snapshots/ 合并办理时点的状态快照（更正前解释依据）
  transcript.json  全部调用的请求/响应/错误流水
  findings.json    关键数字、摘要、归属表与断言结果
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

WORK = Path("/workspace/ops/dup-merge")
ROOT = WORK / "desk"
INPUTS = WORK / "inputs"
OUT = WORK / "out"
DOSSIERS = WORK / "dossiers"
SNAPS = WORK / "snapshots"
for directory in (WORK, INPUTS, OUT, DOSSIERS, SNAPS):
    directory.mkdir(parents=True, exist_ok=True)

NOW = int(time.time())
RECORDS = []
STEP = [0]
ASSERTIONS = []


def utc(ts):
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def check(name, condition, detail):
    ASSERTIONS.append({"check": name, "ok": bool(condition), "detail": detail})
    if not condition:
        raise AssertionError(f"断言失败: {name} :: {detail}")
    print(f"  [ASSERT OK] {name}: {detail}")


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=False) + "\n",
                    encoding="utf-8")


def save_transcript():
    write_json(WORK / "transcript.json", {"now": NOW, "records": RECORDS})


def run(step_name, command, body=None, actor=None, output_name=None, expect_rc=0,
        root=ROOT):
    """以真实子进程调用 python3 -B -m reviewguard <command>。"""
    # 兼容 run(step, cmd, "<actor>", {...body...}) 与 run(step, cmd, {...body}, actor=...)
    if isinstance(body, str) and isinstance(actor, dict):
        actor, body = body, actor
    STEP[0] += 1
    n = STEP[0]
    input_path = INPUTS / f"{n:03d}-{step_name}.json"
    write_json(input_path, body or {})
    argv = [sys.executable, "-B", "-m", "reviewguard", command,
            "--root", str(root), "--input", str(input_path)]
    if actor:
        argv += ["--actor", actor]
    out_path = None
    if output_name:
        out_path = OUT / output_name
        argv += ["--output", str(out_path)]
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.run(argv, cwd="/workspace", env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=90)
    record = {"n": n, "step": step_name, "command": command, "actor": actor,
              "input": body or {}, "input_file": str(input_path.relative_to(WORK)),
              "rc": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr}
    data = None
    error = None
    if proc.stdout.strip():
        try:
            data = json.loads(proc.stdout)
        except json.JSONDecodeError:
            data = None
    if out_path is not None and out_path.exists():
        data = json.loads(out_path.read_text(encoding="utf-8"))
        record["output_file"] = str(out_path.relative_to(WORK))
    if proc.returncode != 0:
        try:
            error = json.loads(proc.stderr)
        except json.JSONDecodeError:
            error = {"raw": proc.stderr}
        record["error"] = error
    record["response"] = data
    RECORDS.append(record)
    save_transcript()
    if proc.returncode != expect_rc:
        raise RuntimeError(
            f"步骤 {n} {step_name} ({command}) 期望 rc={expect_rc} 实际 rc={proc.returncode}\n"
            f"stderr={proc.stderr}\nstdout={proc.stdout[:2000]}")
    if expect_rc == 0:
        print(f"[{n:03d}] OK  {command} <- {actor or '-'}  {step_name}")
    else:
        print(f"[{n:03d}] EXPECTED-REJECT {command} <- {actor or '-'} "
              f"code={err_code(error)}  {step_name}")
    return data, error


def err_code(error):
    if not isinstance(error, dict):
        return None
    return error.get("code") or error.get("error")


def reject(step_name, command, actor, body, expected_code):
    data, error = run(step_name, command, body, actor=actor, expect_rc=1)
    check(f"reject:{step_name}", err_code(error) == expected_code,
          {"expected": expected_code, "got": error})
    return error


def offline_verify(step_name, command, body):
    """OFFLINE 命令（verify-score / verify-segment / verify-packet / verify-notice）。"""
    return run(step_name, command, body, actor=None, expect_rc=0)[0]


# ---------------------------------------------------------------------------
# 合成时间轴（全部为相对本次运行 NOW 的固定偏移；业务时刻均在接收时点之前）
# ---------------------------------------------------------------------------
CA1 = NOW - 5100          # cred-alpha-01 确认
O_A1 = CA1 + 300          # rv-alpha-1 观察
CA = NOW - 5400           # cred-alpha-7781（F-7781 的 alpha 凭据）确认时点
OA = CA + 900             # rv-dup-alpha 观察
CA3 = NOW - 3900          # cred-alpha-03 确认
O_A3 = CA3 + 300          # rv-alpha-3 观察
CB1 = NOW - 8400          # cred-beta-01 确认
O_B1 = CB1 + 1200         # rv-beta-1 观察
CB = CA + 1500            # cred-beta-4409（F-7781 的 beta 凭据）确认时点（晚 25 分钟）
OB = CB + 600             # rv-dup-beta 观察
CB3 = NOW - 2400          # cred-beta-03 确认
O_B3 = CB3 + 300          # rv-beta-3 观察
R_EVIDENCE_A = NOW - 600  # 合并对账核验时刻（alpha 证据）
R_EVIDENCE_B = NOW - 500  # 合并对账核验时刻（beta 证据）

C0 = "合成到店履约：同文案模板的核销与出餐体验"   # 跨两源的同文近时线索（4 条）
C1 = "合成早茶套餐：分量与菜单描述一致"           # rv-beta-1 独有
C2 = "合成夜间饮品：出杯速度正常"                 # rv-beta-3 独有

TIMELINE = {
    "run_epoch": NOW, "run_utc": utc(NOW),
    "cred-alpha-01.completed": CA1, "rv-alpha-1.observed": O_A1,
    "cred-alpha-7781.completed": CA, "rv-dup-alpha.observed": OA,
    "cred-alpha-03.completed": CA3, "rv-alpha-3.observed": O_A3,
    "cred-beta-01.completed": CB1, "rv-beta-1.observed": O_B1,
    "cred-beta-4409.completed": CB, "rv-dup-beta.observed": OB,
    "cred-beta-03.completed": CB3, "rv-beta-3.observed": O_B3,
    "alpha_minus_beta_confirmation_seconds": CB - CA,
}
write_json(SNAPS / "timeline.json", TIMELINE)

DELIVERIES_ALPHA = [
    {"id": "cred-alpha-01", "shop": "tea", "customer": "guest-alpha-1",
     "service": "tea-set", "completed": CA1},
    {"id": "cred-alpha-7781", "shop": "tea", "customer": "guest-7781",
     "service": "tea-set", "completed": CA},
    {"id": "cred-alpha-03", "shop": "tea", "customer": "guest-alpha-3",
     "service": "tea-set", "completed": CA3},
]
DELIVERIES_BETA = [
    {"id": "cred-beta-01", "shop": "tea", "customer": "guest-beta-1",
     "service": "tea-set", "completed": CB1},
    {"id": "cred-beta-4409", "shop": "tea", "customer": "guest-7781",
     "service": "tea-set", "completed": CB},
    {"id": "cred-beta-03", "shop": "tea", "customer": "guest-beta-3",
     "service": "tea-set", "completed": CB3},
]
REVIEWS_ALPHA_S1 = [
    {"id": "rv-alpha-1", "shop": "tea", "customer": "guest-alpha-1", "service": "tea-set",
     "stars": 5, "comment": C0, "observed": O_A1, "delivery": "cred-alpha-01"},
    {"id": "rv-dup-alpha", "shop": "tea", "customer": "guest-7781", "service": "tea-set",
     "stars": 4, "comment": C0, "observed": OA, "delivery": "cred-alpha-7781"},
]
REVIEWS_ALPHA_S2 = [
    {"id": "rv-alpha-3", "shop": "tea", "customer": "guest-alpha-3", "service": "tea-set",
     "stars": 2, "comment": C0, "observed": O_A3, "delivery": "cred-alpha-03"},
]
REVIEWS_BETA_S1 = [
    {"id": "rv-beta-1", "shop": "tea", "customer": "guest-beta-1", "service": "tea-set",
     "stars": 4, "comment": C1, "observed": O_B1, "delivery": "cred-beta-01"},
    {"id": "rv-dup-beta", "shop": "tea", "customer": "guest-7781", "service": "tea-set",
     "stars": 5, "comment": C0, "observed": OB, "delivery": "cred-beta-4409"},
]
REVIEWS_BETA_S2 = [
    {"id": "rv-beta-3", "shop": "tea", "customer": "guest-beta-3", "service": "tea-set",
     "stars": 2, "comment": C2, "observed": O_B3, "delivery": "cred-beta-03"},
]


def main():
    if ROOT.exists():
        raise SystemExit(f"工作目录已存在，请使用新的 OPS 目录: {ROOT}")

    # ---- Stage 0: 初始化私有库、规则版次、商家与经办 -----------------------
    run("00-init", "init", {"admin": "desk-admin", "organization": "trust-desk"})
    run("01-policy-rev1", "install-policy", {
        "revision": 1, "purchase_window": 604800, "proof_weight": 4,
        "unverified_weight": 1, "cohort_window": 3600, "cohort_minimum": 3,
        "appeal_window": 1209600, "max_case_reviews": 100}, actor="desk-admin")
    run("02-add-shop-tea", "add-shop",
        {"id": "tea", "organization": "merchant-a", "name": "合成街角茶馆"},
        actor="desk-admin")
    members = [
        ("feed-alpha", "source-alpha", "intake", None),
        ("feed-beta", "source-beta", "intake", None),
        ("recon-clerk", "recon-bureau", "intake", None),
        ("investigator", "investigation-desk", "investigator", None),
        ("judge-alpha", "board-alpha", "adjudicator", None),
        ("judge-beta", "board-beta", "adjudicator", None),
        ("appeal-judge", "appeal-board", "adjudicator", None),
        ("auditor", "accounting-bureau", "auditor", None),
        ("seller-tea", "merchant-a", "seller", "tea"),
    ]
    for mid, org, role, shop in members:
        body = {"id": mid, "organization": org, "role": role}
        if shop:
            body["shop"] = shop
        run(f"03-member-{mid}", "add-member", body, actor="desk-admin")

    # ---- Stage 1: 两个本地认证来源（各两条受控流）生成密钥并登记承诺 ------
    streams = {}
    for name in ("alpha-orders", "alpha-reviews", "beta-orders", "beta-reviews"):
        key_res, _ = run(f"10-make-key-{name}", "make-source-key",
                         {"stream": name, "edition": 1})
        streams[name] = key_res["commitment"]
    stream_specs = [
        ("alpha-orders", "feed-alpha", "delivery"),
        ("alpha-reviews", "feed-alpha", "review"),
        ("beta-orders", "feed-beta", "delivery"),
        ("beta-reviews", "feed-beta", "review"),
    ]
    for name, owner, kind in stream_specs:
        run(f"11-register-{name}", "register-stream",
            {"id": name, "owner": owner, "kind": kind, "shop": "tea",
             "commitment": streams[name]}, actor="desk-admin")

    def sealed_import(step, stream, owner, seq, previous, occasion, items):
        manifest = {"stream": stream, "edition": 1, "sequence": seq,
                    "previous": previous, "occasion": occasion, "items": items}
        envelope, _ = run(f"12-seal-{step}", "seal-source", manifest)
        received, _ = run(f"13-receive-{step}", "receive-source", envelope, actor=owner)
        check(f"source-import-{step}", received.get("replayed") is False
              and received.get("sequence") == seq,
              {"stream": stream, "seq": seq, "digest": received.get("digest")})
        return received

    imp_ao = sealed_import("alpha-orders-seq1", "alpha-orders", "feed-alpha", 1, None,
                           NOW - 3600, DELIVERIES_ALPHA)
    imp_bo = sealed_import("beta-orders-seq1", "beta-orders", "feed-beta", 1, None,
                           NOW - 2100, DELIVERIES_BETA)
    imp_ar1 = sealed_import("alpha-reviews-seq1", "alpha-reviews", "feed-alpha", 1, None,
                            NOW - 4500, REVIEWS_ALPHA_S1)
    imp_ar2 = sealed_import("alpha-reviews-seq2", "alpha-reviews", "feed-alpha", 2,
                            imp_ar1["digest"], NOW - 3600, REVIEWS_ALPHA_S2)
    imp_br1 = sealed_import("beta-reviews-seq1", "beta-reviews", "feed-beta", 1, None,
                            NOW - 3300, REVIEWS_BETA_S1)
    imp_br2 = sealed_import("beta-reviews-seq2", "beta-reviews", "feed-beta", 2,
                            imp_br1["digest"], NOW - 2100, REVIEWS_BETA_S2)

    fp, weights, fingerprints = {}, {}, {}
    for imp in (imp_ar1, imp_ar2, imp_br1, imp_br2):
        for item in imp["items"]:
            fp[item["id"]] = item["fingerprint"]
            weights[item["id"]] = item["weight"]
            fingerprints[item["id"]] = item["fingerprint"]
    check("six-reviews-authenticated", len(fp) == 6
          and all(w == 4 for w in weights.values()), {"weights": weights})

    # 来源链独立核验 + 来源溯源
    source_verification = {}
    for name, _, _ in stream_specs:
        res, _ = run(f"20-verify-source-{name}", "verify-source", {"id": name},
                     actor="auditor")
        source_verification[name] = res
        check(f"verify-source-{name}", res["valid"] is True,
              {"last_sequence": res["last_sequence"], "errors": res["errors"]})
    trace_dup_a, _ = run("21-source-trace-dup-alpha", "source-trace",
                         {"review": "rv-dup-alpha"}, actor="auditor")
    trace_dup_b, _ = run("22-source-trace-dup-beta", "source-trace",
                         {"review": "rv-dup-beta"}, actor="auditor")
    inspect0, _ = run("23-inspect-evidence-baseline", "inspect-evidence",
                     {"shop": "tea", "limit": 100}, actor="auditor")
    check("inspect-baseline-valid", inspect0["valid"] is True, inspect0["issues"])

    # ---- Stage 2: 基线评分与第一次发布 P1 ---------------------------------
    score1, _ = run("30-score-baseline", "score", {"shop": "tea"}, actor="auditor")
    check("baseline-score",
          (score1["cursor"], score1["weight"], score1["weighted"],
           score1["counted_reviews"], score1["rating"]) == (6, 24, 88, 6, "3.67"),
          score1)
    p1, _ = run("31-publish-pub01", "publish-score",
                {"id": "pub-01-baseline", "shop": "tea",
                 "cursor": score1["cursor"], "previous": None}, actor="auditor")
    d1 = p1["digest"]
    exp1, _ = run("32-export-pub01", "export-score", {"id": "pub-01-baseline"},
                  actor="auditor", output_name="export-pub-01-baseline.json")
    ver1 = offline_verify("33-verify-pub01", "verify-score",
                          {"envelope": exp1, "expected": d1, "shop": "tea"})
    check("verify-pub01", ver1["digest"] == d1 and ver1["score"]["rating"] == "3.67", ver1)

    # ---- Stage 3: 复核队列（相似文字仅线索）与两起独立案件 ---------------
    queue, _ = run("40-review-queue", "review-queue", {"shop": "tea", "limit": 50},
                   actor="investigator")
    flagged = {item["review"]: item["signals"] for item in queue["items"]
               if "similar-evidence" in item["signals"]}
    check("similarity-only-leads",
          set(flagged) == {"rv-alpha-1", "rv-dup-alpha", "rv-alpha-3", "rv-dup-beta"},
          flagged)

    case_a, _ = run("41-open-case-alpha", "open-case", "investigator", {
        "id": "case-alpha-cluster", "shop": "tea",
        "reviews": ["rv-alpha-1", "rv-dup-alpha", "rv-alpha-3"],
        "purpose": "合并对账前线索核查：alpha 来源三条同文案、近时间评价"})
    case_b, _ = run("42-open-case-beta", "open-case", "investigator", {
        "id": "case-beta-dup", "shop": "tea", "reviews": ["rv-dup-beta"],
        "purpose": "合并对账前线索核查：beta 来源与 alpha 跨源同文近时的一条评价",
    })
    cap_a = {item["review"]: item for item in case_a["evidence"]}
    cap_b = case_b["evidence"][0]
    check("cases-captured", set(cap_a) == {"rv-alpha-1", "rv-dup-alpha", "rv-alpha-3"}
          and cap_b["review"] == "rv-dup-beta",
          {"case_a": case_a["evidence"], "case_b": case_b["evidence"]})

    # 活体验证：没有独立有效负证据时，仅凭线索/伪造摘要不能排除（事务回滚）
    reject("43-rule-beta-no-proof", "rule-case", "judge-beta", {
        "id": "case-beta-dup",
        "decisions": [{
            "review": "rv-dup-beta", "evidence": cap_b["digest"],
            "action": "exclude", "basis": "verified-ineligible",
            "source": "f" * 64,
            "note": "仅依据同文相似与接近时间尝试排除，且引用不存在的证据",
        }]}, "evidence")
    cb_state, _ = run("44-case-beta-still-open", "case", {"id": "case-beta-dup"},
                      actor="investigator")
    check("beta-case-rollback-open", cb_state["status"] == "open"
          and "ruling_digest" not in cb_state, cb_state)

    # ---- 独立对账材料 REC-MERGE-01（合并） -------------------------------
    merge_dossier = {
        "dossier": "REC-MERGE-01", "kind": "independent-reconciliation",
        "created_utc": utc(NOW), "shop": "tea",
        "conclusion": "same-actual-fulfillment",
        "target_fulfillment": "F-7781",
        "lead_only": ["C0 同文案（NFKC 归一后完全相同）", "观测时间相近（跨度 1500 秒）"],
        "proof_basis": [
            "两凭据绑定同一商家 tea、同一消费者代号 guest-7781、同一服务 tea-set",
            "alpha 凭据 cred-alpha-7781 编号与确认时点 " + utc(CA) + f"（epoch {CA}）",
            "beta 凭据 cred-beta-4409 编号与确认时点 " + utc(CB)
            + f"（epoch {CB}，晚 {CB - CA} 秒）",
            "双方核销/结算链路比对指向同一笔到店履约 F-7781；编号不同、确认时点不同",
        ],
        "records_preserved": {
            "rv-dup-alpha": {"fingerprint": fp["rv-dup-alpha"],
                             "source_import_digest": imp_ar1["digest"],
                             "delivery_import_digest": imp_ao["digest"]},
            "rv-dup-beta": {"fingerprint": fp["rv-dup-beta"],
                             "source_import_digest": imp_br1["digest"],
                             "delivery_import_digest": imp_bo["digest"]},
        },
        "requested_handling": "在各自案件中以独立证据调整重复计分资格；不删除任何原始记录；"
                              "已裁决一侧不因另一侧同源来件自动恢复。",
    }
    write_json(DOSSIERS / "REC-MERGE-01.json", merge_dossier)
    (DOSSIERS / "REC-MERGE-01.md").write_text(
        "# REC-MERGE-01 独立对账材料（合成演练）\n\n"
        f"- 出具时间：{utc(NOW)}（运行 epoch {NOW}）\n"
        f"- 结论：`cred-alpha-7781` 与 `cred-beta-4409` 为**同一次实际履约 F-7781**。\n"
        f"- Alpha 凭据确认时点：{utc(CA)}（{CA}）；Beta 凭据确认时点：{utc(CB)}（{CB}），"
        f"相差 {CB - CA} 秒，编号各自独立。\n"
        "- 证明依据：同一商家/消费者代号 guest-7781/服务 tea-set；两渠道核销与结算记录交叉一致。\n"
        "- 同文案与接近时间仅为待查线索，未作为同一履约的证明。\n"
        "- 两份评价与六笔认证来件全部原样保留在库。\n", encoding="utf-8")

    # ---- Stage 4: alpha 侧先裁决（“一处已经裁决”）并发布 P2 --------------
    ev_a, _ = run("50-evidence-merge-alpha", "submit-evidence", "recon-clerk", {
        "id": "ev-merge-alpha", "case": "case-alpha-cluster", "review": "rv-dup-alpha",
        "review_digest": fp["rv-dup-alpha"], "kind": "source-disavowed",
        "observed": R_EVIDENCE_A,
        "note": "REC-MERGE-01 独立对账：cred-alpha-7781 与 cred-beta-4409 编号及确认时点不同，"
                "但核销链路证明同指一次实际履约 F-7781（guest-7781/tea-set）；同文近时仅为线索。"
                "请认定 rv-dup-alpha 不具独立计分资格；两份原始记录保留。"})
    decisions_a = []
    notes_retain = {
        "rv-alpha-1": "独立核验 cred-alpha-01 对应另一次真实履约，不涉及 F-7781 对账",
        "rv-alpha-3": "独立核验 cred-alpha-03 对应另一次真实履约，不涉及 F-7781 对账",
    }
    for review_id in sorted(cap_a):
        cap = cap_a[review_id]
        if review_id == "rv-dup-alpha":
            decisions_a.append({
                "review": review_id, "evidence": cap["digest"],
                "action": "exclude", "basis": "verified-ineligible",
                "source": ev_a["digest"],
                "note": "依据 ev-merge-alpha 与 REC-MERGE-01 排除同一履约的重复计分资格",
            })
        else:
            decisions_a.append({
                "review": review_id, "evidence": cap["digest"],
                "action": "retain", "basis": "legitimate",
                "note": notes_retain[review_id]})
    ruling_a, _ = run("51-rule-case-alpha", "rule-case", "judge-alpha", {
        "id": "case-alpha-cluster", "decisions": decisions_a})
    ra = ruling_a["digest"]

    score2, _ = run("52-score-after-alpha", "score", {"shop": "tea"}, actor="auditor")
    check("score-after-alpha-ruling",
          (score2["cursor"], score2["weight"], score2["weighted"],
           score2["counted_reviews"], score2["rating"]) == (7, 20, 72, 5, "3.60"), score2)
    show_dup_a, _ = run("53-show-rv-dup-alpha", "show-review",
                        {"review": "rv-dup-alpha"}, actor="auditor")
    check("rv-dup-alpha-excluded",
          show_dup_a["weight"] == 0 and show_dup_a["reason"] == "case-excluded", show_dup_a)
    trace_ev_a, _ = run("54-score-trace-alpha-dup", "score-trace",
                        {"review": "rv-dup-alpha"}, actor="auditor")

    p2, _ = run("55-publish-pub02-alpha", "publish-score",
                {"id": "pub-02-merge-alpha", "shop": "tea",
                 "cursor": score2["cursor"], "previous": d1}, actor="auditor")
    d2 = p2["digest"]
    exp2, _ = run("56-export-pub02", "export-score", {"id": "pub-02-merge-alpha"},
                  actor="auditor", output_name="export-pub-02-merge-alpha.json")
    offline_verify("57-verify-pub02", "verify-score",
                   {"envelope": exp2, "expected": d2, "shop": "tea"})
    changes_12, _ = run("58-changes-p1-p2", "score-changes",
                       {"prior": "pub-01-baseline", "next": "pub-02-merge-alpha"},
                       actor="auditor", output_name="changes-pub01-pub02.json")
    check("delta-p1-p2-is-alpha-ruling",
          len(changes_12["items"]) == 1
          and changes_12["items"][0]["review"] == "rv-dup-alpha"
          and changes_12["items"][0]["after_weight"] == 0
          and changes_12["items"][0]["reason"] == "case-excluded",
          changes_12["items"])
    effects_a, _ = run("59-case-effects-alpha", "case-effects",
                       {"case": "case-alpha-cluster"}, actor="auditor")
    packet_a_early, _ = run("60-packet-alpha-early", "case-packet",
                           {"case": "case-alpha-cluster"}, actor="auditor",
                           output_name="packet-alpha-early.json")
    offline_verify("61-verify-packet-alpha-early", "verify-packet",
                   {"packet": packet_a_early["packet"], "expected": packet_a_early["digest"],
                    "shop": "tea"})

    # ---- Stage 5: beta 侧裁决 + 申诉待决 + 合并事实更正（不对称状态） ------
    ev_b, _ = run("70-evidence-merge-beta", "submit-evidence", "recon-clerk", {
        "id": "ev-merge-beta", "case": "case-beta-dup", "review": "rv-dup-beta",
        "review_digest": fp["rv-dup-beta"], "kind": "source-disavowed",
        "observed": R_EVIDENCE_B,
        "note": "REC-MERGE-01 对账的 beta 侧独立核验：cred-beta-4409 对应 F-7781 的第二条凭据，"
                "与 cred-alpha-7781 同一次实际履约；绑定原评价摘要 " + fp["rv-dup-beta"][:12]
                + "…；请认定 rv-dup-beta 不具独立计分资格。"})
    ruling_b, _ = run("71-rule-case-beta", "rule-case", "judge-beta", {
        "id": "case-beta-dup",
        "decisions": [{
            "review": "rv-dup-beta", "evidence": cap_b["digest"],
            "action": "exclude", "basis": "verified-ineligible",
            "source": ev_b["digest"],
            "note": "依据 ev-merge-beta 与 REC-MERGE-01 排除同一履约的重复计分资格",
        }]})
    rb = ruling_b["digest"]

    appeal_b, _ = run("72-submit-appeal-beta", "submit-appeal", "seller-tea", {
        "id": "ap-beta-01", "case": "case-beta-dup", "review": "rv-dup-beta",
        "reason": "商家不认可重复归属：将补充两次独立履约的可靠核销与结算材料，"
                  "请求按当前可核验的消费事实独立复核本排除决定。"})
    check("beta-appeal-pending", appeal_b["state"] == "pending", appeal_b)

    corr_merge_b, _ = run("73-correct-delivery-merge-beta", "correct-delivery",
                           "recon-clerk", {
        "id": "corr-merge-beta", "delivery": "cred-beta-4409", "state": "revoked",
        "reason": "登记合并对账 REC-MERGE-01：cred-beta-4409 与 cred-alpha-7781 证明为同一次"
                  "实际履约 F-7781（各自编号、确认时点相差 1500 秒）；该 beta 凭据不再作为独立"
                  "已核消费事实。两份认证原始来件保留；本更正不撤销任何独立裁决。"})

    score3, _ = run("74-score-after-beta-ruling", "score", {"shop": "tea"}, actor="auditor")
    check("score-after-beta-ruling",
          (score3["cursor"], score3["weight"], score3["weighted"],
           score3["counted_reviews"], score3["rating"]) == (8, 16, 52, 4, "3.25"), score3)
    show_dup_b, _ = run("75-show-rv-dup-beta", "show-review",
                        {"review": "rv-dup-beta"}, actor="auditor")
    check("rv-dup-beta-still-excluded-after-fact-correction",
          show_dup_b["weight"] == 0 and show_dup_b["reason"] == "case-excluded", show_dup_b)
    trace_ev_b, _ = run("76-score-trace-beta-dup", "score-trace",
                        {"review": "rv-dup-beta"}, actor="auditor")
    dh_b, _ = run("77-delivery-history-beta", "delivery-history",
                  {"delivery": "cred-beta-4409"}, actor="auditor")
    check("beta-delivery-correction-chain-merge",
          [c["id"] for c in dh_b["corrections"]] == ["corr-merge-beta"]
          and dh_b["state"] == "revoked", dh_b)

    # 合并时点快照：先解释合并对两处原处理的影响（更正前证据）
    snap = {
        "as_of": "after-merge-registration-before-correction",
        "epoch": NOW,
        "score": score3,
        "rv-dup-alpha": show_dup_a,
        "rv-dup-beta": show_dup_b,
        "case-alpha": run("78-snapshot-case-alpha", "case",
                          {"id": "case-alpha-cluster"}, actor="auditor")[0],
        "case-beta": run("79-snapshot-case-beta", "case",
                         {"id": "case-beta-dup"}, actor="auditor")[0],
        "appeals": run("80-snapshot-appeals", "appeals",
                       {"shop": "tea", "limit": 20}, actor="auditor")[0],
        "delivery-history-beta": dh_b,
        "score-trace-alpha-dup": trace_ev_a,
        "score-trace-beta-dup": trace_ev_b,
        "source-trace-alpha": trace_dup_a,
        "source-trace-beta": trace_dup_b,
        "queue": queue,
    }
    write_json(SNAPS / "merge-state.json", snap)

    p3, _ = run("81-publish-pub03-merge-both", "publish-score",
                {"id": "pub-03-merge-both", "shop": "tea",
                 "cursor": score3["cursor"], "previous": d2}, actor="auditor")
    d3 = p3["digest"]
    exp3, _ = run("82-export-pub03", "export-score", {"id": "pub-03-merge-both"},
                  actor="auditor", output_name="export-pub-03-merge-both.json")
    offline_verify("83-verify-pub03", "verify-score",
                   {"envelope": exp3, "expected": d3, "shop": "tea"})
    changes_23, _ = run("84-changes-p2-p3", "score-changes",
                       {"prior": "pub-02-merge-alpha", "next": "pub-03-merge-both"},
                       actor="auditor", output_name="changes-pub02-pub03.json")
    check("delta-p2-p3-is-beta-ruling",
          len(changes_23["items"]) == 1
          and changes_23["items"][0]["review"] == "rv-dup-beta"
          and changes_23["items"][0]["after_weight"] == 0
          and changes_23["items"][0]["reason"] == "case-excluded",
          changes_23["items"])
    effects_b, _ = run("85-case-effects-beta", "case-effects",
                       {"case": "case-beta-dup"}, actor="auditor")
    packet_b, _ = run("86-packet-beta", "case-packet", {"case": "case-beta-dup"},
                      actor="auditor", output_name="packet-beta-pending-appeal.json")
    offline_verify("87-verify-packet-beta", "verify-packet",
                   {"packet": packet_b["packet"], "expected": packet_b["digest"],
                    "shop": "tea"})

    # 商家可核对的评分变动通知（不含评价/凭据正文）并确认收到
    notice_m, _ = run("88-issue-notice-merge", "issue-notice",
                      {"id": "notice-merge", "publication": "pub-03-merge-both",
                       "expected": d3}, actor="auditor")
    notice_m_doc, _ = run("89-seller-read-notice-merge", "notice",
                          {"id": "notice-merge"}, actor="seller-tea")
    run("90-seller-ack-notice-merge", "ack-notice",
        {"id": "notice-merge", "digest": notice_m["digest"]}, actor="seller-tea")
    offline_verify("91-verify-notice-merge", "verify-notice",
                   {"notice": notice_m_doc["notice"], "expected": notice_m["digest"]})
    notice_m_audit, _ = run("92-auditor-notice-merge", "notice",
                           {"id": "notice-merge"}, actor="auditor")
    check("notice-merge-acked",
          [a["recipient"] for a in notice_m_audit.get("acknowledgments", [])]
          == ["seller-tea"], notice_m_audit.get("acknowledgments"))
    check("notice-merge-causes",
          notice_m_doc["notice"]["before"]["rating"] == "3.60"
          and notice_m_doc["notice"]["after"]["rating"] == "3.25"
          and notice_m_doc["notice"]["causes"][0]["reason"] == "case-excluded",
          notice_m_doc["notice"])

    # ---- Stage 6: 更正 REC-CORRECT-02（两次分别履约的可靠证据） -----------
    correct_dossier = {
        "dossier": "REC-CORRECT-02", "kind": "independent-correction",
        "created_utc": utc(NOW + 60), "shop": "tea",
        "supersedes": "REC-MERGE-01",
        "conclusion": "two-separate-fulfillments",
        "evidence": [
            "独立结算流水 SETTLE-A-7781 对应订单 ORD-F7781-A，alpha 凭据 cred-alpha-7781，"
            "核销确认 " + utc(CA),
            "独立结算流水 SETTLE-B-4409 对应订单 ORD-F7781-B，beta 凭据 cred-beta-4409，"
            "核销确认 " + utc(CB) + f"（晚 {CB - CA} 秒，独立核销会话）",
            "两笔订单号、两条结算、两次核销会话均可独立核验；同一消费者 guest-7781 当日两次到店",
        ],
        "correction_principle": "更正先前归属；经各条自己的申诉按当前可核验事实恢复贡献；"
                                "已发布评分 pub-01/02/03 与两份独立裁决摘要不改写。",
    }
    write_json(DOSSIERS / "REC-CORRECT-02.json", correct_dossier)
    (DOSSIERS / "REC-CORRECT-02.md").write_text(
        "# REC-CORRECT-02 归属更正材料（合成演练）\n\n"
        "- 出具时间：" + utc(NOW + 60) + "\n"
        "- 结论：先前 REC-MERGE-01 的“同一次实际履约”归属被更正——"
        "`cred-alpha-7781`（ORD-F7781-A）与 `cred-beta-4409`（ORD-F7781-B）"
        "对应**两次分别履约**，各有独立结算与核销会话。\n"
        "- 处理：beta 凭据经 `corr-restore-beta` 恢复 confirmed；两条被排除评价分别经"
        " `ap-beta-01`、`ap-alpha-01` 由独立申诉复核 reinstate。\n"
        "- `pub-01-baseline`、`pub-02-merge-alpha`、`pub-03-merge-both` 与 "
        "`case-alpha-cluster`、`case-beta-dup` 裁决原件均不改写；恢复以新评分事件和新发布出件。\n",
        encoding="utf-8")

    corr_restore_b, _ = run("100-correct-restore-beta", "correct-delivery",
                            "recon-clerk", {
        "id": "corr-restore-beta", "delivery": "cred-beta-4409", "state": "confirmed",
        "reason": "登记更正 REC-CORRECT-02：取得两次分别履约的可靠证据（ORD-F7781-A/ORD-F7781-B、"
                  "SETTLE-A/B 与两次独立核销会话），更正 REC-MERGE-01 的同一归属；cred-beta-4409 "
                  "恢复 confirmed。原裁决与已发评分不改写，贡献恢复经本评价自己的申诉办理。"})
    score_pre_appeal, _ = run("101-score-before-appeal-decisions", "score",
                              {"shop": "tea"}, actor="auditor")
    check("correction-fact-does-not-revoke-ruling",
          score_pre_appeal["cursor"] == 8 and score_pre_appeal["weight"] == 16,
          score_pre_appeal)

    # 申诉独立性闸门（原裁决人不能复核自己的裁决；摘要必须引用原裁决）
    reject("102-decide-beta-by-original-judge", "decide-appeal", "judge-beta", {
        "id": "ap-beta-01", "original": rb, "action": "reinstate",
        "basis": "原裁决组织自行复核（应被独立性拒绝）"}, "independence")
    reject("103-decide-beta-bad-digest", "decide-appeal", "appeal-judge", {
        "id": "ap-beta-01", "original": "0" * 64, "action": "reinstate",
        "basis": "未引用实际原裁决摘要"}, "integrity")

    decide_b, _ = run("104-decide-appeal-beta-reinstate", "decide-appeal",
                      "appeal-judge", {
        "id": "ap-beta-01", "original": rb, "action": "reinstate",
        "basis": "REC-CORRECT-02 证明两次分别履约；corr-restore-beta 后 cred-beta-4409 恢复 "
                 "confirmed，商家/服务/消费者绑定与时限均通过当前核验；依申诉制度恢复 rv-dup-beta "
                 "的实际贡献。case-beta-dup 原裁决与摘要保持不变。"})
    check("appeal-beta-reinstated", decide_b["decision"] == "reinstate", decide_b)
    show_b_restored, _ = run("105-show-rv-dup-beta-restored", "show-review",
                             {"review": "rv-dup-beta"}, actor="auditor")
    check("rv-dup-beta-restored-weight4",
          show_b_restored["weight"] == 4
          and show_b_restored["reason"] == "purchase-verified", show_b_restored)

    appeal_a, _ = run("106-submit-appeal-alpha", "submit-appeal", "seller-tea", {
        "id": "ap-alpha-01", "case": "case-alpha-cluster", "review": "rv-dup-alpha",
        "reason": "依据 REC-CORRECT-02 两次分别履约证据，alpha 凭据 cred-alpha-7781 始终 confirmed；"
                  "请求对 case-alpha-cluster 中 rv-dup-alpha 的排除独立复核。"})
    check("alpha-appeal-opened", appeal_a["state"] == "pending", appeal_a)
    reject("107-decide-alpha-by-original-judge", "decide-appeal", "judge-alpha", {
        "id": "ap-alpha-01", "original": ra, "action": "reinstate",
        "basis": "原裁决组织自行复核（应被独立性拒绝）"}, "independence")
    decide_a, _ = run("108-decide-appeal-alpha-reinstate", "decide-appeal",
                      "appeal-judge", {
        "id": "ap-alpha-01", "original": ra, "action": "reinstate",
        "basis": "REC-CORRECT-02 证明 cred-alpha-7781（ORD-F7781-A）为两次分别履约之一，"
                 "凭据始终 confirmed 且当前核验通过；恢复 rv-dup-alpha 贡献。"
                 "case-alpha-cluster 原裁决不改写。"})
    check("appeal-alpha-reinstated", decide_a["decision"] == "reinstate", decide_a)
    show_a_restored, _ = run("109-show-rv-dup-alpha-restored", "show-review",
                             {"review": "rv-dup-alpha"}, actor="auditor")
    check("rv-dup-alpha-restored-weight4",
          show_a_restored["weight"] == 4
          and show_a_restored["reason"] == "purchase-verified", show_a_restored)

    score4, _ = run("110-score-final", "score", {"shop": "tea"}, actor="auditor")
    check("final-score-restored-baseline-aggregate",
          (score4["cursor"], score4["weight"], score4["weighted"],
           score4["counted_reviews"], score4["rating"]) == (10, 24, 88, 6, "3.67"), score4)

    # ---- Stage 7: 更正后发布 P4 与通知 ------------------------------------
    p4, _ = run("111-publish-pub04-corrected", "publish-score",
                {"id": "pub-04-corrected-restored", "shop": "tea",
                 "cursor": score4["cursor"], "previous": d3}, actor="auditor")
    d4 = p4["digest"]
    exp4, _ = run("112-export-pub04", "export-score", {"id": "pub-04-corrected-restored"},
                  actor="auditor", output_name="export-pub-04-corrected.json")
    offline_verify("113-verify-pub04", "verify-score",
                   {"envelope": exp4, "expected": d4, "shop": "tea"})
    changes_34, _ = run("114-changes-p3-p4", "score-changes",
                        {"prior": "pub-03-merge-both", "next": "pub-04-corrected-restored"},
                        actor="auditor", output_name="changes-pub03-pub04.json")
    check("delta-p3-p4-two-reinstatements",
          [(i["review"], i["after_weight"], i["reason"]) for i in changes_34["items"]]
          == [("rv-dup-beta", 4, "purchase-verified"),
              ("rv-dup-alpha", 4, "purchase-verified")],
          changes_34["items"])
    changes_14, _ = run("115-changes-p1-p4-all", "score-changes",
                        {"prior": "pub-01-baseline", "next": "pub-04-corrected-restored",
                         "limit": 20}, actor="auditor")
    notice_c, _ = run("116-issue-notice-correction", "issue-notice",
                      {"id": "notice-correction", "publication": "pub-04-corrected-restored",
                       "expected": d4}, actor="auditor")
    notice_c_doc, _ = run("117-seller-read-notice-correction", "notice",
                          {"id": "notice-correction"}, actor="seller-tea")
    run("118-seller-ack-notice-correction", "ack-notice",
        {"id": "notice-correction", "digest": notice_c["digest"]}, actor="seller-tea")
    offline_verify("119-verify-notice-correction", "verify-notice",
                   {"notice": notice_c_doc["notice"], "expected": notice_c["digest"]})
    check("notice-correction-causes",
          notice_c_doc["notice"]["before"]["rating"] == "3.25"
          and notice_c_doc["notice"]["after"]["rating"] == "3.67"
          and sum(c["changes"] for c in notice_c_doc["notice"]["causes"]) == 2,
          notice_c_doc["notice"])

    # ---- Stage 8: 全套独立核验与归档查询 ----------------------------------
    final_source = {}
    for name, _, _ in stream_specs:
        res, _ = run(f"120-final-verify-source-{name}", "verify-source", {"id": name},
                     actor="auditor")
        final_source[name] = {"valid": res["valid"], "last_sequence": res["last_sequence"],
                              "errors": res["errors"]}
        check(f"final-source-{name}", res["valid"] is True, res["errors"])
    shop_audit, _ = run("121-verify-shop", "verify-shop", {"shop": "tea"}, actor="auditor")
    check("verify-shop-valid", shop_audit["valid"] is True, shop_audit["issues"])
    seg, _ = run("122-audit-segment", "audit-segment", {"limit": 1000}, actor="auditor")
    seg_end = offline_verify("123-verify-segment", "verify-segment", seg["segment"])
    check("audit-segment-chain", seg_end["seq"] == seg["end"]["seq"]
          and seg_end["digest"] == shop_audit["journal"]["digest"],
          {"segment": seg_end, "shop_journal": shop_audit["journal"]})
    inspect_final, _ = run("124-inspect-evidence-final", "inspect-evidence",
                           {"shop": "tea", "limit": 100}, actor="auditor")
    check("inspect-final-valid", inspect_final["valid"] is True, inspect_final["issues"])
    explain_a, _ = run("125-explain-rv-dup-alpha", "explain-evidence",
                       {"review": "rv-dup-alpha"}, actor="auditor")
    explain_b, _ = run("126-explain-rv-dup-beta", "explain-evidence",
                       {"review": "rv-dup-beta"}, actor="auditor")
    check("explain-both-clean", explain_a["valid"] and explain_b["valid"],
          {"a": explain_a["diagnostics"], "b": explain_b["diagnostics"]})
    packet_a_final, _ = run("127-packet-alpha-final", "case-packet",
                            {"case": "case-alpha-cluster"}, actor="auditor",
                            output_name="packet-alpha-final.json")
    offline_verify("128-verify-packet-alpha-final", "verify-packet",
                   {"packet": packet_a_final["packet"], "expected": packet_a_final["digest"],
                    "shop": "tea"})
    packet_b_final, _ = run("129-packet-beta-final", "case-packet",
                            {"case": "case-beta-dup"}, actor="auditor",
                            output_name="packet-beta-final.json")
    offline_verify("130-verify-packet-beta-final", "verify-packet",
                   {"packet": packet_b_final["packet"], "expected": packet_b_final["digest"],
                    "shop": "tea"})
    appeals_final, _ = run("131-appeals-final", "appeals",
                           {"shop": "tea", "limit": 20}, actor="auditor")
    dh_a, _ = run("132-delivery-history-alpha", "delivery-history",
                  {"delivery": "cred-alpha-7781"}, actor="auditor")
    dh_b_final, _ = run("132b-delivery-history-beta-final", "delivery-history",
                        {"delivery": "cred-beta-4409"}, actor="auditor")
    pc, _ = run("133-purchase-changes", "purchase-changes",
                {"shop": "tea", "limit": 20}, actor="auditor")
    hist, _ = run("134-score-history", "score-history", {"shop": "tea"}, actor="auditor")
    trace_a_final, _ = run("135-score-trace-alpha-final", "score-trace",
                           {"review": "rv-dup-alpha"}, actor="auditor")
    trace_b_final, _ = run("136-score-trace-beta-final", "score-trace",
                           {"review": "rv-dup-beta"}, actor="auditor")
    queue_final, _ = run("137-review-queue-final", "review-queue",
                        {"shop": "tea", "limit": 50}, actor="investigator")
    basis_a, _ = run("138-review-basis-alpha", "review-basis",
                     {"review": "rv-dup-alpha"}, actor="auditor")
    basis_b, _ = run("139-review-basis-beta", "review-basis",
                     {"review": "rv-dup-beta"}, actor="auditor")

    # ---- 汇总 findings ----------------------------------------------------
    event_attribution = []
    for record in RECORDS:
        if record["command"] == "score-changes" and record.get("response"):
            for item in record["response"].get("items", []):
                event_attribution.append({"via_step": record["n"], **item})
    findings = {
        "scenario": "two-authenticated-sources-same-fulfillment-merge-correction",
        "run_utc": utc(NOW), "root": str(ROOT),
        "timeline": TIMELINE,
        "sources": {name: {"commitment": streams[name], "verification": final_source[name]}
                   for name, _, _ in stream_specs},
        "reviews": {rid: {"fingerprint": fp[rid], "initial_weight": weights[rid]}
                     for rid in sorted(fp)},
        "publications": {
            "pub-01-baseline": {"digest": d1, "cursor": score1["cursor"], "score": score1},
            "pub-02-merge-alpha": {"digest": d2, "cursor": score2["cursor"], "score": score2},
            "pub-03-merge-both": {"digest": d3, "cursor": score3["cursor"], "score": score3},
            "pub-04-corrected-restored": {"digest": d4, "cursor": score4["cursor"],
                                          "score": score4},
        },
        "rulings": {
            "case-alpha-cluster": {"ruling_digest": ra, "decided_by": "judge-alpha",
                                   "exclude": ["rv-dup-alpha"], "retain":
                                   ["rv-alpha-1", "rv-alpha-3"],
                                   "merge_evidence": ev_a["digest"],
                                   "appeal": {"id": "ap-alpha-01", "opened_by": "seller-tea",
                                              "decided_by": "appeal-judge",
                                              "decision": decide_a["decision"]}},
            "case-beta-dup": {"ruling_digest": rb, "decided_by": "judge-beta",
                              "exclude": ["rv-dup-beta"], "retain": [],
                              "merge_evidence": ev_b["digest"],
                              "appeal": {"id": "ap-beta-01", "opened_by": "seller-tea",
                                         "decided_by": "appeal-judge",
                                         "decision": decide_b["decision"]}},
        },
        "delivery_corrections": {
            "cred-beta-4409": [c["id"] for c in dh_b_final["corrections"]],
            "cred-alpha-7781": [c["id"] for c in dh_a["corrections"]],
        },
        "event_attribution_samples": event_attribution,
        "final_appeals": appeals_final,
        "final_queue": [{"review": i["review"], "state": i["state"], "weight": i["weight"],
                         "signals": i["signals"]} for i in queue_final["items"]],
        "audit": {"verify_shop": shop_audit, "segment_end": seg_end,
                  "inspect_valid": inspect_final["valid"],
                  "explain_alpha_valid": explain_a["valid"],
                  "explain_beta_valid": explain_b["valid"]},
        "assertions": ASSERTIONS,
    }
    write_json(WORK / "findings.json", findings)
    print("\n===== EXERCISE COMPLETE =====")
    print(json.dumps({
        "P1": {"digest": d1[:16], "cursor": score1["cursor"], "rating": score1["rating"],
               "counted": score1["counted_reviews"], "weight": score1["weight"]},
        "P2": {"digest": d2[:16], "cursor": score2["cursor"], "rating": score2["rating"],
               "counted": score2["counted_reviews"], "weight": score2["weight"]},
        "P3": {"digest": d3[:16], "cursor": score3["cursor"], "rating": score3["rating"],
               "counted": score3["counted_reviews"], "weight": score3["weight"]},
        "P4": {"digest": d4[:16], "cursor": score4["cursor"], "rating": score4["rating"],
               "counted": score4["counted_reviews"], "weight": score4["weight"]},
        "assertions_passed": sum(1 for a in ASSERTIONS if a["ok"]),
        "assertions_total": len(ASSERTIONS),
        "audit_valid": shop_audit["valid"],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        save_transcript()
        print(f"DRIVER FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
