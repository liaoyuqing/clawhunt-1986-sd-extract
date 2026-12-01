# sd-extract — 供需 AI 抽取服务（S3-MATCH-004）

抽取服务本体：调用 S3-MATCH-003 的提示词（经 S5-GW 模型网关，本仓库用桩），做 JSON Schema 校验与一次带错误提示的重试，再按四条后处理规则清洗，落 `ai_extract`，并在 AI 复核队列生成一条 L1 记录。**员工复核通过前不写任何 `tag_link`。**

提示词模板不在本仓库（属 S3-MATCH-003）；本仓库只负责调用、校验、后处理、落库与入队。

## 目录

```
src/sd_extract/
  config.py        环境变量读取（SD_MIN_CONF / SD_DB_URL / SD_PROMPT_VERSION / SD_GW_*）
  schema.py        EXTRACT_SCHEMA + validate_payload（错误带 JSON 路径）
  postprocess.py   四条后处理规则（字典剔除 / evidence 依据 / 置信度 / 新标签建议池）
  service.py       run_completion（首试+1 次重试）→ persist_extract（写 ai_extract + 1 条 L1）
  review.py        approve_review：tag_link 的唯一写入口
  api.py           POST /api/sd/items/{id}/extract、POST /api/sd/extract/prefill
  stubs/            S5-GW 网关桩、复核队列桩、S2-TAX 字典桩与新标签建议池桩
migrations/        alembic，0001_init 建 4 张表（含七字段与 vector(1024)）
tests/             32 条用例，覆盖 AC1–AC5、防御性解析与反向对照
docs/checks/       实跑日志（UTF-8，每份带 command/cwd/exit_code/last_line 头）
samples/           虚构样例数据与一次完整抽取的输入输出
```

## 依赖与运行环境

- Python 3.11+（实测 3.11.9）
- FastAPI 0.115.6 / SQLAlchemy 2.0.36 / Alembic 1.13.3 / psycopg 3.2.3 / jsonschema 4.23.0 / uvicorn 0.32.1 / pytest 8.3.4
- PostgreSQL 16（实测 16.16）+ pgvector（实测 0.8.7）。SQLite 只作为离线跑测试的退路，生产与迁移都按 PG16 走

安装：

```
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

迁移（URL 只从环境变量读，仓库里没有任何连接串）：

```
$env:SD_DB_URL = "<postgres-16-url>"
$env:PYTHONPATH = "src"
python -m alembic upgrade head
python -m alembic downgrade base
```

跑测试（默认 SQLite 临时库；设 SD_TEST_DB_URL 即整库切到 PG16）：

```
$env:PYTHONPATH = "src"
python -m pytest -v
```

起服务：

```
$env:PYTHONPATH = "src"
python -m uvicorn sd_extract.api:create_app --factory --port 80
```

## 四条后处理规则（README 必读）

1. **字典外编码剔除并记入 `dropped`**：编码不在 S2-TAX 当前有效字典里就丢弃，`ai_extract.dropped` 保留 `{code, reason, evidence, confidence}`，便于审计与回放。
2. **evidence 必须是输入原文子串**：不成立则该字段**整块清空**——`value` 与 `evidence` 同时置空（字符串清成空串、数值清成 null）——并把 `{field, reason: evidence_not_substring, evidence: 原始证据}` 记进 `needs_confirm`，审计线索留在审计列表里而不是留在被清空的字段里。校验排在任何「值为空」早退之前，所以值为空但 evidence 是编的字段照样被清空。编码的 evidence 不成立则整个编码丢弃，记进 `dropped`。比较前做 NFKC 折叠并去掉全部空白，避免全角空格/换行被误判为不匹配（存储值不改写）。
3. **置信度低于 `SD_MIN_CONF`（默认 0.5）**：字段 `value` 清空并标 `{reason: low_confidence}` 待确认；编码丢弃并标待确认。置信度一律经 `_coerce_confidence` 防御性解析：非数字、布尔、NaN、无穷大一律按 `0.0` 处理并记 `confidence_not_numeric`（字段清空 / 编码丢弃），绝不抛异常拖成 500。
4. **字典外说法进 S2-TAX 新标签建议池**：与规则 1 是两件事——编码被剔除的同时，原文说法仍作为新标签建议提交（`reason` 区分 `code_not_in_dictionary` 与 `phrase_not_in_dictionary`）。

金额：模型返回的任何 `amount_fen` 一律清空，标 `amount_requires_finance`，由财务填。AI 不计算金额。

## 对接点（mock / 后续替换）

| 对接 | 现状 | 替换点 |
| --- | --- | --- |
| S5-GW 模型网关 | `stubs/gateway.py` 的 `GatewayStub`（确定性应答队列） | `HttpModelGateway`，端点/模型名来自 `SD_GW_URL` / `SD_GW_MODEL`，令牌来自 `SD_GW_TOKEN` |
| S5-GW AI 复核队列 | `stubs/review_queue.py` 的 `ReviewQueueStub`（内存 L1 列表） | 换成 S5-GW 复核队列客户端，`enqueue_l1` 签名不变 |
| S2-TAX 字典 | `stubs/taxonomy.py` 的 `TaxonomyStub`（有效编码集合 + 版本号） | 换成 S2-TAX 字典查询，`is_valid_code` / `knows_label` 签名不变 |
| S2-TAX 新标签建议池 | `stubs/taxonomy.py` 的 `SuggestionPoolStub` | 换成 S2-TAX 建议池写入接口，`submit` 签名不变 |
| S3-MATCH-003 提示词 | `service.build_prompt` 只拼壳（版本号 + 原文 + 重试错误） | 提示词正文由 S3-MATCH-003 提供，替换 `build_prompt` 的模板段即可 |

## 对外接口

- `POST /api/sd/items/{id}/extract` → 抽取并落库，返回清洗后 payload、`dropped`、`needs_confirm`、`review_record_id`、`status`（`ready_for_review` / `extract_failed`）。未知或软删除条目返回 404。
- `POST /api/sd/extract/prefill` → 小程序发布页预填用，只回预览不落库。
- 服务函数导出（S3-MINI 直接 import）：`extract_item(ctx, item_id)`、`extract_text(ctx, text, item_id=None)`、`extract_for_prefill(ctx, text)`、`approve_review(factory, extract_id=..., approved_by=...)`。

## 复核前不写 tag_link

`service.py` / `postprocess.py` / `api.py` / `schema.py` 四个模块里不出现 `tag_link` 字样（有静态用例守着），`tag_link` 的唯一写入口是 `review.approve_review`，且只接受 `status='ready_for_review'` 的抽取结果。

## 测试与证据

- 32 条用例：SQLite 与 PostgreSQL 16 各跑一遍，日志在 `docs/checks/pytest-sqlite.log`、`docs/checks/pytest-pg16.log`。
- 迁移与库结构：`docs/checks/alembic-downgrade.log`、`alembic-upgrade.log`、`schema-probe.log`（逐表核对 id/org_id/site_id/created_at/created_by/updated_at/deleted_at 七字段）。
- 反向对照：`docs/checks/reverse-controls.log`，五条变异各跑一次对应用例，全部按预期变红。
- 一键重跑：`python docs/checks/run_all.py`（需要 PG16 的三个环境变量，见该文件头部）。

## 数据

`samples/` 里全部是虚构数据，不含任何真实企业或个人信息。