# Django + Postgres 接口联调题：实验室设备预约系统

一单交一题。`task.md` 任务说明，`workspace/` 带缺陷初始版，`solution/` 参考解
（同布局可 diff），`verifier/verify.py` 黑盒验收（只走公开 HTTP 契约，不读实现）。

## 启动
PostgreSQL（与题面栈一致）：`docker-compose.yml` 已提供（postgres:16 +
solution），有 Docker 的环境可 `docker compose up` 后访问
http://127.0.0.1:8000。注：本交付的实跑证据不是在 Docker 里取得的
（作者环境无 Docker），而是在等价的 PostgreSQL 16.4（含 contrib）环境
真跑，见下方两节与 evidence_postgres*.log。
无 Docker 时本地 SQLite 兜底（同一代码，`POSTGRES_HOST` 未设即走 SQLite）：
    pip install -r requirements.txt
    cd solution && python manage.py migrate --run-syncdb && python manage.py runserver
可选硬约束：表建好后执行 `postgres_exclusion.sql`（btree_gist 排除约束，
数据库层兜底并发双订；应用层已用事务 + `select_for_update` 锁设备行）。

## 验收
    python verifier/verify.py solution    # 期望 19/19 PASS，exit 0
    python verifier/verify.py workspace   # 期望多项 FAIL，exit 1（缺陷稳定复现）
对已运行的实例验收（如 docker-compose 的 Postgres 栈）：
    VERIFY_BASE_URL=http://127.0.0.1:8000 python verifier/verify.py
verifier 每轮用随机后缀设备码，可对同一已运行实例重复跑，不会因上一轮
遗留数据误判（已实测同一实例连跑两次均 19/19 PASS，见 evidence.log）。
边界：`date` 参数非 YYYY-MM-DD 返回 400；无时区的时间按 UTC 处理，
与带时区时间混用不报错。
覆盖：功能（建设备/预约/审批/取消/筛选/审计）、回归（相接时段、取消后重订）、
边界与权限（400/404/403/409、状态机）、并发（8 线程同槽仅一成功）、分页完整
不重不漏、列表延迟 <2s。任一 FAIL 整体不通过并打印断言明细。

## 三样本自检（已实测，原始输出见 evidence.log）
1. solution：19/19 PASS。
2. workspace（残缺实现）：11/19，8 项 FAIL（相接时段/权限/重订/分页/审计等）。
3. 硬编码绕判定不可行：verifier 用运行时新建的设备/预约与并发请求断言，
   不同正确实现只要满足 task.md 契约即 PASS。

## PostgreSQL 实跑验证（2026-12-27，原始输出见 evidence_postgres.log）
无 Docker 环境下用 pip 包 `pgserver`（用户空间捆绑 PostgreSQL 16.2）真跑：
建 `booking` 库/用户 → `POSTGRES_HOST=<socket> python manage.py migrate --run-syncdb`
→ 启动 solution → `VERIFY_BASE_URL=http://127.0.0.1:18766 python verifier/verify.py`
结果 **19/19 PASS，exit 0**（含 8 线程并发同槽仅一成功，真实 PostgreSQL 行锁）。
环境：Python 3.12.3、Django 5.1.15、psycopg 3.3.11、PostgreSQL 16.2。
注：`postgres_exclusion.sql` 的 btree_gist 扩展在 pgserver 精简发行中不可用，
该次未应用（失败原文在 evidence_postgres.log）；已于 2026-12-28 在带 contrib
的 PostgreSQL 中补跑应用成功，见下节。应用层事务+行锁亦独立通过并发验收。

## PostgreSQL + contrib 实跑验证（2026-12-28，原始输出见 evidence_postgres_contrib.log）
无 Docker 环境下用 zonky embedded-postgres-binaries-linux-amd64 16.4.0
（Maven Central，完整 PostgreSQL 16.4 发行含 contrib 扩展，用户空间解压）真跑：
`initdb` → 建 `booking` 库/用户 → migrate → 原样执行 `postgres_exclusion.sql`
（`CREATE EXTENSION btree_gist` 1.7 + `no_active_overlap` 排除约束，应用成功）
→ 直插 SQL 证明约束生效：pending 09:00–10:00 插入成功，重叠 approved
09:30–10:30 直插被约束拒绝（ExclusionViolation，sqlstate 23P01，
constraint `no_active_overlap`），相接 10:00–11:00 插入成功
→ 启动 solution → verifier **19/19 PASS，exit 0**
（含 8 线程并发同槽仅一成功）。
复现：`PG_HOME=<解压目录> python run_postgres_contrib_verify.py`。
环境：Python 3.12.3、Django 5.1.15、psycopg 3.3.11、PostgreSQL 16.4、
btree_gist 1.7。docker-compose.yml 用的 postgres:16 官方镜像同样含 contrib，
可正常执行该 SQL（compose 本身未在作者环境实跑，见上）。

## 环境
Python 3.12、Django 5.1（requirements 锁定 >=5.0,<5.2）、PostgreSQL 16
（compose）/ SQLite（本地兜底）。无私有账号、无付费服务、固定合成数据。
