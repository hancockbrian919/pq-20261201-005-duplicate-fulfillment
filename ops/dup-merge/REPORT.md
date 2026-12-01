# 跨来源同一履约：合并对账、申诉与更正的实操核验报告

- 办理时间：2026-12-01 16:16:10 UTC（运行 epoch `1796141770`，容器时钟与任务日期一致）
- 办理方式：由 `/workspace/ops/run_dup_merge_exercise.py` 驱动**项目自带 CLI 子进程**（`python3 -B -m reviewguard …`）逐命令真实办理；共 127 次 CLI 调用（含 4 次预期被拒的闸门测试），驱动内置 48 项断言全部通过。
- 私有库：`/workspace/ops/dup-merge/desk/ledger.sqlite`（目录 `0700`、库文件 `0600`）；HMAC 密钥在 `desk/secrets/<stream>.<edition>`（`0600`）。
- 证据目录：`inputs/`（127 份真实输入 JSON）、`out/`（项目 `--output` 写出的发布导出、变化比对、案件包）、`dossiers/`（REC-MERGE-01、REC-CORRECT-02）、`snapshots/merge-state.json`（合并时点、更正前状态快照）、`transcript.json`（全部请求/响应/错误流水）、`findings.json`（汇总与断言）。
- 项目基线：办理前后均运行 `python3 -B -m unittest discover -s tests` → **23 tests OK**；`python3 -m compileall -q reviewguard` 通过；`python3 -B -m reviewguard.demo` 通过。`reviewguard/` 包代码**未做任何修改**，工作区仅新增未跟踪目录 `ops/`（未提交 git）。

---

## 结论速览（对三个确认问题的直接回答）

1. **重复影响逐阶段可核算、可消除、可随更正合法恢复**：六条评价初始均凭据已核（权重 4），重复对 `rv-dup-alpha`(4★)/`rv-dup-beta`(5★) 对同一实际履约 F-7781 各计一次，合计权重 8、加权 36 分（占基线权重 24、加权 88）。合并裁决逐侧排除后，P2→P3 把该对贡献降到 0（评分 3.67→3.60→3.25，计分条数 6→5→4）；后来 REC-CORRECT-02 证明是**两次分别履约**，两条经各自申诉恢复权重 4，P4 回到 3.67/6 条（权重 24、加权 88），但这是新事件、新发布，且此时不再构成重复。
2. **申诉始终按“每条评价 × 每个案件”独立办理**：两个来源侧各有独立案件、独立裁决人、独立证据和独立申诉编号；合并登记没有、也不能自动恢复已排除的 `rv-dup-alpha`（它在合并时点无申诉、效果保持 `case-excluded/0`，beta 侧一切动作对它无任何评分事件）。更正证据到达后，beta 的待决申诉 `ap-beta-01` 与 alpha 新提申诉 `ap-alpha-01` 分别由独立组织 `appeal-board` 的 `appeal-judge` 以 `reinstate` 办结。实测三道独立性/完整性闸门均按预期拒绝（原裁决人不能复核自己的裁决 ×2、未引用原裁决摘要 ×1、无有效独立证据的排除尝试 ×1）。
3. **四次发布的每一段变化都能归属到具体判定**：P1→P2 的唯一变化 seq7 出自 `case-alpha-cluster` 裁决 `51e2357a…`（judge-alpha，引用合并证据 `ev-merge-alpha`）；P2→P3 的唯一变化 seq8 出自 `case-beta-dup` 裁决 `fae5665a…`（judge-beta，引用 `ev-merge-beta`）；P3→P4 的 seq9/seq10 分别出自申诉 `ap-beta-01`、`ap-alpha-01` 的 reinstate 决定（appeal-judge，分别引用上述两份原裁决摘要）。`score-changes`、`score-trace`、`case-effects`、`case-packet`、两份商家通知的 `causes` 与 SQLite `score_events` 七处口径一致。**P1–P3 发布件与两份原裁决原件均未改写**（终态案件包中裁决仍为 `exclude`、同一 ruling digest，而当前效果已是 v3/权重 4、申诉 reinstate）。

---

## 一、场景设计：两个本地认证来源，同一履约的两条凭据

商家 `tea`（合成街角茶馆，组织 `merchant-a`），规则版次 1（默认口径：已核权重 4、未核权重 1、购买时限 7 天、相似窗口 3600 秒、同文案最少 3 条、申诉期 14 天）。

两个**本地认证来源**各设一条履约凭据流（`kind=delivery`）和一条评价流（`kind=review`），各自 `make-source-key` 生成 HMAC 密钥、管理员凭承诺 `register-stream` 登记、来源端 `seal-source` 签名、负责人 `receive-source` 校验凭据代/消息序号/前序摘要/HMAC/归属后真实入库：

| 来源组织 | 经办（流 owner） | 认证流 | 批次（序号/摘要前 16） | 实收事实 |
|---|---|---|---|---|
| `source-alpha` | `feed-alpha` | `alpha-orders`(delivery) | seq1 `464851a99d2d4f13…` | 3 条凭据 |
| | | `alpha-reviews`(review) | seq1 `1ebe87e58b92f93d…`；seq2（前序链接）`68ff6093cbb9fc99…` | 2+1 条评价 |
| `source-beta` | `feed-beta` | `beta-orders`(delivery) | seq1 `a20d2316a465ce80…` | 3 条凭据 |
| | | `beta-reviews`(review) | seq1 `fb24275f8736191d…`；seq2（前序链接）`c714870f04bc3769…` | 2+1 条评价 |

四条流终态 `verify-source` 全部 `valid=true, errors=[]`（办理后又在独立 shell 中直接复跑 alpha/beta 评价流确认）。`source-trace` 对重复对给出**双信道归属**：`rv-dup-alpha` 的评价来自 `alpha-reviews#1`（摘要 `1ebe87e5…`）、其凭据来自 `alpha-orders#1`（`464851a9…`，凭据 `cred-alpha-7781`）；`rv-dup-beta` 同理来自 `beta-reviews#1`（`fb24275f…`）与 `beta-orders#1`（`a20d2316…`，凭据 `cred-beta-4409`）。

重复对的“同一实际履约、不同编号与确认时点”时间轴（合成业务时刻，均早于真实收件时刻）：

| 事实 | 凭据/评价编号 | epoch | UTC |
|---|---|---|---|
| Alpha 凭据确认时点 CA | `cred-alpha-7781`（消费者 `guest-7781`，服务 `tea-set`） | 1796136370 | 2026-12-01 14:46:10 |
| Alpha 评价观察时点 OA | `rv-dup-alpha`（4★，指纹 `30db773c42054f4b…`） | 1796137270 | 15:01:10 |
| Beta 凭据确认时点 CB（晚 CA 1500 秒=25 分钟） | `cred-beta-4409`（同一消费者/服务） | 1796137870 | 15:11:10 |
| Beta 评价观察时点 OB | `rv-dup-beta`（5★，指纹 `e2ce9608fb52ffb2…`） | 1796138470 | 15:21:10 |

另有四条独立履约评价（`rv-alpha-1` 5★、`rv-alpha-3` 2★、`rv-beta-1` 4★、`rv-beta-3` 2★，各有独立凭据 `cred-alpha-01/03`、`cred-beta-01/03`）。四条评价共用同一归一化文案 C0、观察时间跨度仅 1500 秒，构成 `similar-evidence` 线索簇；beta 的两条非重复评价文案各自不同，队列状态为 `clear`。**同文案与近时间在本系统中只产生线索**：`review-queue` 仅给信号；立案时捕获评估摘要；排除必须另行引用独立、有效、未撤回的负向核验证据（见下闸门实测）。

---

## 二、实际办理时间线与发布链

| 阶段 | 办理（actor / 命令） | 结果 |
|---|---|---|
| 0 建账 | `desk-admin`(`trust-desk`) `init`；`install-policy` rev1；`add-shop tea`；登记 9 个经办（两源 owner、独立对账员 `recon-clerk`/`recon-bureau`、调查员 `investigator`/`investigation-desk`、裁决人 `judge-alpha`/`board-alpha`、`judge-beta`/`board-beta`、申诉复核 `appeal-judge`/`appeal-board`、审计 `auditor`/`accounting-bureau`、商家经办 `seller-tea`/`merchant-a@tea`） | 库与授权就绪 |
| 1 认证收件 | 4 流 6 个密封批次（见上表） | 6 评价全部 `purchase=verified`，收件即各计权重 4；`inspect-evidence` 基线 valid |
| 2 首次发布 | auditor `score`（cursor 6，w24/88，3.67，6 条）→ `publish-score pub-01-baseline`（previous=null） | **P1** digest `ece995c4a60c2d0b7ed959d4a56e71900d099b83be14e266bd04616696d96c38`；`export-score` + 离线 `verify-score`（独立 expected 摘要）通过 |
| 3 线索与立案 | investigator `review-queue`（4 条 C0 评价带 `similar-evidence`）；`open-case case-alpha-cluster`[`rv-alpha-1`,`rv-dup-alpha`,`rv-alpha-3`]、`case-beta-dup`[`rv-dup-beta`]，各捕获评估摘要 | 两案独立、无重叠评价 |
| 3′ 闸门实测 | judge-beta 对 beta 案尝试“排除但引用不存在证据 `f…f`” | 拒绝 **`evidence`**：“排除需要独立且仍有效的来源不合格证据”；事务回滚，案件仍 `open`、`disposition=null`（快照断言） |
| 4 登记合并·alpha 侧裁决 | recon-clerk 提交 `ev-merge-alpha`（kind=`source-disavowed`，精确绑定 `rv-dup-alpha` 指纹，note 引用 `REC-MERGE-01` 并写明两个凭据号/时点/同 F-7781 结论）；judge-alpha `rule-case`：两条 retain（legitimate）、`rv-dup-alpha` exclude（verified-ineligible，source=`ev-merge-alpha` 摘要 `b4b39c6988fc…`） | 裁决 RA `51e2357a08d27617309896e62114bb55652df2df2b19552a238bb38ab8b37a16`；seq7 权重 4→0；score 3.60/5 条 |
| 4′ 第二次发布 | auditor `publish-score pub-02-merge-alpha`（cursor 7，previous=P1） | **P2** digest `52fbe15d7a1e970cb66b38f1872f245c8cafa043b3e4d206f04bd6d535746bd6`；导出/离线核验通过；`case-packet`（early）固化“排除 v2/weight0/无申诉” |
| 5 登记合并·beta 侧与不对称状态 | recon-clerk 提交 `ev-merge-beta`（`c72f02f0388e…`，绑定 `rv-dup-beta` 指纹）；judge-beta `rule-case` 排除 → RB `fae5665afaafffcac0db40dcebff97e8944a64bea45158c3fbcb0df3cb75ff5e`，seq8 4→0；seller-tea 提交申诉 `ap-beta-01`（pending，期限 `1797351371`）；recon-clerk `correct-delivery corr-merge-beta` 把 `cred-beta-4409` 置 `revoked`（理由全文引用 REC-MERGE-01） | score 3.25/4 条；**事实更正未改动已排除效果**（cursor 仍 8、beta 仍 case-excluded/0）；`delivery-history` 留下更正链；状态快照写入 `snapshots/merge-state.json` |
| 5′ 第三次发布+商家通知 | auditor `publish-score pub-03-merge-both`（cursor 8，previous=P2）→ **P3** digest `d5e76fd348c4e0d2b2b725acefbb42308c5a92da965fac8d5d57cdf9df405604`；`issue-notice notice-merge`（引用 P3 摘要）→ seller 读取并 `ack-notice`；离线 `verify-notice` 通过 | 通知解释 P2→P3：3.60→3.25，causes=`case-excluded` −4 权重/−20 分；商家确认收到（ack `seller-tea@1796141772`） |
| 6 登记更正 | 出具 `REC-CORRECT-02`（新可靠证据：`ORD-F7781-A`/`ORD-F7781-B` 两笔订单、`SETTLE-A-7781`/`SETTLE-B-4409` 两笔结算、两次独立核销会话 → 两次分别履约）；recon-clerk `correct-delivery corr-restore-beta` 把 `cred-beta-4409` 恢复 `confirmed` | 更正链 `corr-merge-beta:revoked → corr-restore-beta:confirmed` 完整保留；**cursor 仍 8、权重 16**——事实更正仍未撤销独立裁决 |
| 6′ 申诉闸门与恢复 | judge-beta 试图决定 `ap-beta-01` → 拒绝 **`independence`**；appeal-judge 用错误原裁决摘要 → 拒绝 **`integrity`**；appeal-judge 以正确 RB 摘要 `reinstate ap-beta-01`（依据 REC-CORRECT-02 与当前已恢复的核验事实）→ seq9 0→4；seller-tea 对 alpha 提交 `ap-alpha-01`；judge-alpha 试图自办 → 拒绝 **`independence`**；appeal-judge 引用 RA `reinstate ap-alpha-01` → seq10 0→4 | 两条重复评价均恢复 `purchase-verified/weight4`（effects version 3）；两份原裁决记录仍为 exclude、digest 不变 |
| 7 第四次发布+通知 | score cursor 10（w24/88，3.67，6 条）→ `publish-score pub-04-corrected-restored`（previous=P3）→ **P4** digest `419c7485c42d1b4f59f8e796523a4cbcfe0f21fdf5e1191539394011fbc113cb`；导出/离线核验；`issue-notice notice-correction` → seller 读取+确认；`verify-notice` | 通知解释 P3→P4：3.25→3.67，causes=`purchase-verified` 2 笔共 +8 权重/+36 分 |
| 8 全套核验 | 4 流 `verify-source`、`verify-shop`、`audit-segment`+`verify-segment`、`inspect-evidence`、两条 dup `explain-evidence`、两案终态 `case-packet`+`verify-packet`、`appeals`、`delivery-history`、`purchase-changes`、`score-history`、`score-trace`、终态 `review-queue`、`review-basis`；另用只读 SQLite 脚本 `ops/query_state.py` 独立核对全表 | `verify-shop.valid=true`（6 评价/4 发布/`quick_check=ok`/FK 0/无 issues）；审计流水 57 条链尾 `ea6827209e1d2f61…` 与 `verify-segment` 一致；`inspect-evidence valid`；两份 explain 诊断全空；两份终态 packet 离线校验通过 |

发布哈希链：`P1(prev=null) → P2(prev=P1) → P3(prev=P2) → P4(prev=P3)`，每个发布件的 `score` 都能由 `score_events` 在其 cursor 上复算（`verify-shop` 已逐件复算，旧发布评分保持当时游标值不变）。

---

## 三、问题一：每个办理时点是否存在重复影响

重复影响的度量对象是同一实际履约 F-7781 被两条凭据/两条评价重复计分的部分。口径：默认规则每条已核评价权重 4；加权分 = Σ 权重×星级。

| 时点 | `rv-dup-alpha` 贡献 | `rv-dup-beta` 贡献 | F-7781 重复部分合计 | 全店评分（发布件） | 重复影响判定 |
|---|---|---|---|---|---|
| 认证收件后 / **P1**（cursor 6） | w4×4★ = 16 分，权重 4 | w4×5★ = 20 分，权重 4 | **权重 8、加权 36 分**（全店 w24/88 中） | 3.67，6 条计分 | **存在重复计影响**：两个来源各交一条真实凭据（编号/确认时点不同），系统按“凭据唯一绑定评价”的既有规则各自核验通过，故同一履约被计两次。相似文案/近时间只是线索，未参与计分 |
| alpha 案裁决后 / **P2**（cursor 7，seq7） | **0**（`case-excluded`，v2） | w4×5 = 20（尚未处理） | 权重 4、20 分（仅剩 beta 侧） | 3.60，5 条，w20/72 | alpha 侧重复资格经独立裁决消除；P1 仍显示旧值 3.67（不改写） |
| beta 案裁决 + 合并事实更正后 / **P3**（cursor 8，seq8） | 0 | **0**（`case-excluded`，v2）；`corr-merge-beta` 把凭据置 revoked 但**未产生评分事件** | **0** | 3.25，4 条，w16/52 | 合并结论下重复影响已完全消除；注意事实更正本身没有也不能覆盖裁决效果（代码路径 `intake.correct_delivery` 对 `reason=='case-excluded'` 跳过 `effects.normal`，实测 cursor 停在 8） |
| REC-CORRECT-02 更正（凭据恢复 confirmed）、两份申诉决定前 | 0（仍排除，等 alpha 申诉） | 0（申诉 pending→已决定前） | 0 | 库内当前效果仍为 w16/52（P3 已发布） | 更正只改变消费事实层与后续申诉的依据，**不自动恢复**任何排除 |
| 两条申诉 reinstate 后 / **P4**（cursor 10，seq9+10） | w4×4 = 16（v3 `purchase-verified`） | w4×5 = 20（v3） | 两条各自成立：权重 8、36 分，但归属已更正为 **F-7781-A 与 F-7781-B 两次分别履约** | 3.67，6 条，w24/88 | **不再是重复**：可靠证据证明两次独立履约，两条贡献“各自确实可用”；总量数值回到 P1 是事实更正的正确结果，但轨迹是 seq7/8 排除 + seq9/10 恢复，且以新发布 P4 出件 |

补充三点：

- **原始记录始终双份保留**：库中 `reviews=6`、`deliveries=6`、`source_imports=6`、`source_reviews=6`、`source_deliveries=6`，没有任何删除路径被使用；`cred-beta-4409` 的 `delivery_corrections` 两行（revoked/confirmed）连同理由、经办、时点构成完整更正史，`delivery-history` 与 `purchase-changes` 可查；两份评价的指纹、两条密封来件摘要、两把 HMAC 密钥承诺均在。
- **相似与近时没有被当作合并证明**：4 条同文评价只触发 `similar-evidence`；试图仅凭线索+伪造证据排除的调用被 `evidence` 拒绝并回滚。合并成立靠的是 `REC-MERGE-01` 中跨凭据的身份/时间链比对，并以逐案独立证据引用（证据必须精确引用该评价摘要 `review_digest`，裁决必须引用立案捕获的评估摘要与有效证据摘要，三层摘要绑定）。
- **合并结论本身可被后来的可靠证据推翻**：这正是 `REC-CORRECT-02` 与更正链演示的方向；系统不把“合并”做成不可变的身份关系，而是把归属变化沉淀为追加式更正 + 各条申诉，旧判定不被改写。

---

## 四、合并办理时点对两处原处理的影响解释（“一处已裁决、另一处仍在申诉”）

该状态在 Stage 5 结束时真实出现，并已固化为 `/workspace/ops/dup-merge/snapshots/merge-state.json`（更正前快照）：

- **Alpha 处（`case-alpha-cluster` / `rv-dup-alpha`）——已经裁决、当时无申诉**：
  - 原处理：调查员立案时捕获三条 alpha 同文评价的评估摘要；独立对账员把 REC-MERGE-01 作为 `ev-merge-alpha`（`source-disavowed`，独立组织 `recon-bureau`，与立案组织 `investigation-desk`、裁决组织 `board-alpha`、商家组织 `merchant-a` 均不同）提交；`judge-alpha` 对三条逐条裁决——`rv-alpha-1`、`rv-alpha-3` retain（其凭据 `cred-alpha-01/03` 与 F-7781 无关，核验不变，故无评分事件），`rv-dup-alpha` exclude（RA `51e2357a…`），效果 seq7 置 0。
  - 合并登记对它的影响：合并对账材料就是该排除裁决的引用证据，裁决与 P2 已按此出件；此后 beta 侧的证据、裁决、申诉、`corr-merge-beta` 更正**都不触及 alpha 案件与效果**——`score-trace rv-dup-alpha` 在 seq7 之后直到其本人申诉的 seq10 之前没有任何事件；`show-review` 始终为 `case-excluded/weight0`；`appeals` 中当时没有 `ap-alpha-01`。
  - 关键边界：**“另一处同源来件”（beta 的认证记录/同一对账结论）不能借同源关系自动恢复这条已实际排除的意见**。恢复它的唯一项目内路径是针对 `case-alpha-cluster`+`rv-dup-alpha` 的独立申诉并由独立复核组织决定；事实更正 `correct-delivery` 对 `case-excluded` 效果也无权改写。
- **Beta 处（`case-beta-dup` / `rv-dup-beta`）——已裁决排除、申诉待决**：
  - 原处理：`judge-beta` 凭 `ev-merge-beta` 作出 RB `fae5665a…` 排除（seq8 置 0）；商家 `seller-tea` 随即提交 `ap-beta-01`（pending，申诉期限按裁决时规则版次 1 的 14 天窗口计算，deadline `1797351371` = 2026-12-15 16:16:11 UTC）。
  - 合并事实更正 `corr-merge-beta`（revoke `cred-beta-4409`）追加了更正记录并触发一次新评估（purchase=unconfirmed），但因效果已是 `case-excluded`，权重保持 0；即“合并/更正”在事实层与裁决层各留痕，互不越权。
  - 该申诉的后续办理不依赖 alpha：它只引用本案 RB 摘要、只按 `ap-beta-01` 自身的理由与当前可核验事实裁决。

这与需求逐条对应：先解释影响（本报告与快照）、已排除意见不被同源来件自动恢复（实测无事件、无效果变化）、后来取得两次分别履约证据后可更正归属并恢复各自贡献（第六节），且旧评分与独立裁决不改写（第七、八节）。

---

## 五、问题二：申诉还能如何独立办理（本次实测路径与闸门）

项目的申诉模型是**案件 × 评价唯一**（`appeals UNIQUE(case_id,review)`），因此两处来源天然是两条互不相干的申诉线：

1. **发起**：排除决定的商家经办（`seller-tea`，限定 `shop=tea`）或 intake 经办可 `submit-appeal`；系统校验原裁决存在且该评价确为 exclude、申诉在“裁决时点 + 该案规则版次申诉窗口”内、同一评价无既有申诉。本次 `ap-beta-01` 在 beta 裁决后约 1 秒提交（pending）；`ap-alpha-01` 在更正证据登记后、alpha 裁决窗口内提交。
2. **裁决独立性**：`decide-appeal` 要求复核人组织同时独立于 ①案件立案组织、②原裁决人组织、③申诉发起组织、④商家组织，并要求 `original` 精确等于原裁决 digest。本次由不属于上述任何一方的 `appeal-judge`（`appeal-board`）办理两案。实测：
   - `judge-beta`（即 RB 原裁决人，组织 `board-beta`）决定 `ap-beta-01` → 退出码 1，错误码 **`independence`**，消息“该事项需由独立组织办理”；
   - `judge-alpha` 决定 `ap-alpha-01` → 同样 **`independence`**；
   - `appeal-judge` 提交错误的原裁决摘要（`0`×64）→ 错误码 **`integrity`**，“申诉未引用实际原裁决”。
3. **恢复口径**：`reinstate` 时用**当前**规则与**当前可核验消费事实**重新评估并 `effects.normal` 恢复权重；`uphold` 则维持排除。本次两条申诉在 REC-CORRECT-02 与 `corr-restore-beta`（beta 凭据恢复 confirmed、绑定一致、时限内）之后均被 `reinstate`，分别产生 seq9、seq10；重复提交相同决定返回 `replayed=true`（幂等），不同结果会被 `conflict` 拒绝。
4. **商家侧可见性与告知**：`seller-tea` 用 `appeals` 只能看到自己发起的两条；审计员可见全部。对 P3、P4 分别出具 `issue-notice`（含前后评分与按 reason 聚合的 `causes`，不含评价/凭据正文），商家 `notice` 读取后 `ack-notice` 确认；两份通知均经离线 `verify-notice` 校验摘要与评分勾稽（`before.weight + Σdifference = after.weight` 等）。
5. **申诉不能推翻的东西**：申诉决定只更新该评价的当前效果与追加 score_event，不修改 `case_rulings` 原件、不修改已发布 release；终态案件包清楚显示同一裁决仍是 `action=exclude, basis=verified-ineligible`、同一 `ruling_digest`，而 finding 的 `effect` 已是 v3/weight4、`appeal.decision=reinstate`。若申诉被 `uphold` 或已决，则该评价不能再就同一案件重复申诉——因此本次把“两次履约”的更正证据安排在两条申诉决定之前/之中使用，恢复路径一次办结，符合系统设计。

---

## 六、问题三：发布变化各出自哪份判定（完整归属表）

`score-changes` 以发布游标区间取 `score_events`；`score-trace` 给单条评价全部事件；`case-effects`（`packet.history`）按案件评价返回事件并标注是否晚于结案、是否已进入最新发布；`case-packet` 把裁决、引用证据、申诉、当前效果与相关发布绑定。四处口径一致：

| 评分事件 seq | 评价（星） | 权重变化 | reason / effect 版本 | 产生它的判定（经办/组织） | 直接依据（摘要/材料） | 进入的发布与区间比对产物 |
|---|---|---|---|---|---|---|
| 1–6 | 六条评价各一 | 0→4 | `purchase-verified` v1 | 收件时自动评估（`receive-source`→`receive_batch`→`assess.save`+`effects.normal`，规则 rev1） | 六份认证来件 + 六笔 confirmed 凭据，购买窗口/绑定全部通过 | 全部进入 **P1** cursor6（`changes` 基线） |
| **7** | `rv-dup-alpha`(4★) | 4→0 | `case-excluded` v2 | **`rule-case case-alpha-cluster`**，`judge-alpha`/`board-alpha`，裁决 RA `51e2357a08d27617309896e62114bb55652df2df2b19552a238bb38ab8b37a16` | 排除决定引用独立证据 `ev-merge-alpha` `b4b39c6988fcfd93713c7fb6d74ac142757cbffd37400f535d03b8e6c8d121cb`（recon-clerk/recon-bureau，kind `source-disavowed`，绑定评价指纹 `30db773c…`）与 **REC-MERGE-01**；裁决 `evidence` 字段绑定立案评估摘要 `6c3e0b86…` | **P1→P2** 唯一 delta（`out/changes-pub01-pub02.json`）：w24/88/3.67/6 条 → w20/72/3.60/5 条 |
| **8** | `rv-dup-beta`(5★) | 4→0 | `case-excluded` v2 | **`rule-case case-beta-dup`**，`judge-beta`/`board-beta`，裁决 RB `fae5665afaafffcac0db40dcebff97e8944a64bea45158c3fbcb0df3cb75ff5e` | `ev-merge-beta` `c72f02f0388e2a8cc50766f0d70a3d2c19a2046e5b56e16e33b04a9b81bbdb91`（绑定指纹 `e2ce9608…`）与 REC-MERGE-01；立案评估摘要 `463e127d…` | **P2→P3** 唯一 delta（`out/changes-pub02-pub03.json`）：w20/72/3.60/5 → w16/52/3.25/4；`notice-merge` 的 causes 同为该事件（−4 权重、−20 分） |
| （无事件） | `cred-beta-4409` 更正 | — | 仅 `delivery_corrections` + 新 assessment | `correct-delivery corr-merge-beta`（revoked）/ `corr-restore-beta`（confirmed），recon-clerk | REC-MERGE-01 / REC-CORRECT-02 | 因效果为 case-excluded，`correct_delivery` 不调用 `effects.normal`，**不产生 score_event**；cursor 在 8 停留（断言 `correction-fact-does-not-revoke-ruling`） |
| **9** | `rv-dup-beta`(5★) | 0→4 | `purchase-verified` v3 | **`decide-appeal ap-beta-01` = reinstate**，`appeal-judge`/`appeal-board`，2026-12-01 16:16:12 UTC | 申诉引用原裁决 RB `fae5665a…`（完整性校验通过）；依据 REC-CORRECT-02 + `corr-restore-beta` 后当前 purchase=verified | **P3→P4** delta 第 1 条（`out/changes-pub03-pub04.json`） |
| **10** | `rv-dup-alpha`(4★) | 0→4 | `purchase-verified` v3 | **`decide-appeal ap-alpha-01` = reinstate**，`appeal-judge`/`appeal-board` | 引用原裁决 RA `51e2357a…`；REC-CORRECT-02 证明 `cred-alpha-7781`（ORD-F7781-A）为两次履约之一，凭据始终 confirmed | **P3→P4** delta 第 2 条；两事件合计 +8 权重/+36 分：w16/52/3.25/4 → w24/88/3.67/6；`notice-correction` causes=`purchase-verified, changes=2` |

说明：`score_events` 按设计不直接存申诉编号，归属通过上述案件/申诉/包材料的摘要链闭合；`review-basis` 对两条 dup 评价返回全部评估摘要、裁决（含 case_id 与 ruling digest）和申诉记录，可独立复核。

**关于“两次发布”**：题目要求的发布-变化核对在本次办理中自然展开为三段相邻发布对比（合并 alpha 段、合并 beta 段、更正恢复段），共四个不可变发布件——这是为了让“一处已裁决、另一处仍在申诉”的不对称状态和后来的更正各有对应的历史出件。若只取两个关键节点，则：**合并后发布 `pub-03-merge-both`（P3，3.25）的变化全部出自两份合并裁决（seq7+seq8，各归各的案件/裁决人/证据）；更正后发布 `pub-04-corrected-restored`（P4，3.67）的变化全部出自两份独立申诉的 reinstate（seq9+seq10）**；P2 是 alpha 侧先行裁决的中间留痕，其变化单独出自 RA。

---

## 七、更正如何“更正归属但不改写历史”

1. 新证据 `REC-CORRECT-02` 以两份独立订单/结算/核销会话证明 F-7781 归属错误：实为 `ORD-F7781-A`（`cred-alpha-7781`，14:46:10 确认）与 `ORD-F7781-B`（`cred-beta-4409`，15:11:10 确认）两次分别履约。材料文件：`dossiers/REC-CORRECT-02.json` / `.md`。
2. 项目内的归属更正走**追加式履约更正**：`corr-restore-beta` 将 beta 凭据状态由 revoked 改回 confirmed（`delivery_corrections` 保留 `corr-merge-beta` 行；状态机要求状态确实改变、时点不倒退、编号幂等绑定）。alpha 凭据从未被撤销，无需更正。
3. 事实更正没有撤销裁决的权限（实测 cursor/权重不变）；贡献恢复只能经每条评价**自己的申诉**、由独立复核人按当前事实决定——本次两条申诉均 reinstate。
4. 历史不可变：
   - 四份 release 的 body/digest/前序链不变；`export-score` 导出的 P1/P2/P3 仍分别复算出 3.67(6)、3.60(5)、3.25(4)；离线 `verify-score` 用独立 expected 摘要逐件通过（P4 又在独立 shell 中复跑一次 rc=0）。
   - 两份 `case_rulings` 原件 digest 不变；终态 `case-packet` 中 finding 仍记录 `action=exclude` 与原 `source` 证据，同时挂出 `appeal.decision=reinstate` 与当前 v3 效果；`verify-packet` 离线通过（包内校验器明确要求“被排除且未被 reinstate 才允许 effect=case-excluded/0”，终态包满足新状态）。
   - 审计流水 57 条哈希链完整（尾摘要 `ea6827209e1d2f613bb9d29ecd968bc38f3d7d99f4daa94387cf02b53386231a`，`verify-segment` 与 `verify-shop.journal` 一致）；`verify-shop` 对 effects 版本链、score_events 前后权重衔接、发布复算、SQLite `quick_check`、外键均无 issue。

---

## 八、需求要点与项目机制的对应（边界说明）

- 项目没有名为“merge”的表或命令；其既定架构把“后来的独立对账”实现为**可受理的独立证据 + 逐条裁决资格调整 + 追加式履约更正 + 分条申诉**，并以不可变发布与审计链兜底。本次全程使用这些既有命令完成，未改代码、未绕过任何校验。
- “资料足以证明同一次实际履约”的门槛在系统中体现为：证据须入具体案件、精确引用原始评价摘要、kind 属于 `source-disavowed`/`service-mismatch` 且仍有效未撤回、提交组织与裁决组织独立、且无未收口的相反 `source-confirmed` 证据；裁决还须逐条绑定立案评估摘要与当前规则版次（证据变化后需 `refresh-case` 或因 stale 被拒）。本次合并证据满足全部条件；相似度本身永远不满足排除条件（有活体拒绝与项目 23 个测试中的 `test_cannot_exclude_only_on_text_similarity_even_when_all_flagged` 等覆盖）。
- “保留两份各自真实收到的原始记录”由认证来源层（HMAC + 序号 + 前序哈希 + 内容指纹 + `source_reviews/source_deliveries` 归属表）和无删除 API 的库设计共同保证；`verify-source` 会把归档清单与实收事实逐字比对。
- 本地认证来源的信任边界说明：演练在同一台本地机器上模拟“密钥安全复制到相应本地端”，来源端 `seal-source` 与接收端 `receive-source` 使用 `desk/secrets/<stream>.<edition>` 下的同一私有密钥文件（与项目自带测试 `test_signed_import_*` 的用法一致）；全部数据为合成商家/代号/文本，无网络访问、无线上平台发帖。

---

## 九、产物索引与复跑

```
/workspace/ops/
├── run_dup_merge_exercise.py     # 本次实操驱动（仅用标准库，子进程调真实 CLI；含全部场景断言）
├── query_state.py                 # 只读 SQLite 状态核对脚本（mode=ro）
├── run.log                        # 驱动完整控制台日志
└── dup-merge/
    ├── desk/                      # 私有工作目录（ledger.sqlite + secrets/，权限 0700/0600）
    ├── inputs/001..127-*.json     # 每次 CLI 调用的真实输入
    ├── out/                       # 项目 --output 产物：4 份发布导出、3 份变化比对、4 份案件包
    ├── dossiers/REC-MERGE-01.*    # 合并对账材料（JSON+MD，含两个凭据号/时点/摘要）
    ├── dossiers/REC-CORRECT-02.*  # 两次分别履约的更正材料
    ├── snapshots/merge-state.json # 合并时点、更正前的状态快照（影响解释依据）
    ├── snapshots/timeline.json     # 合成时间轴
    ├── transcript.json           # 127 次调用的请求/响应/错误完整流水
    ├── findings.json              # 关键数字、完整摘要、归属表、48 项断言结果
    └── REPORT.md                 # 本报告
```

复跑（会生成新的随机 HMAC 密钥与新摘要；需先清空本次目录，因为 `init` 要求目录不存在）：

```sh
rm -rf /workspace/ops/dup-merge
PYTHONUTF8=1 python3 -B /workspace/ops/run_dup_merge_exercise.py
# 只读复核最终库：
PYTHONUTF8=1 python3 -B /workspace/ops/query_state.py
python3 -B -m unittest discover -s /workspace/tests -v   # 项目基线 23 测试
```

常用独立核验命令（actor 均已登记）：

```sh
R=/workspace/ops/dup-merge/desk
python3 -B -m reviewguard verify-shop    --root $R --actor auditor --input '{"shop":"tea"}'
python3 -B -m reviewguard inspect-evidence --root $R --actor auditor --input '{"shop":"tea","limit":100}'
python3 -B -m reviewguard verify-source  --root $R --actor auditor --input '{"id":"alpha-reviews"}'
python3 -B -m reviewguard score-changes --root $R --actor auditor \
  --input '{"prior":"pub-01-baseline","next":"pub-04-corrected-restored","limit":20}'
```
