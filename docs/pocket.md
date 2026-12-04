# 随身目录

随身目录是放在授课人机器上的只读副本，供外出断网时找样。管理员用 `edition-publish` 把当前可领目录定格为不可改版次：每条 ready 量具出一条词条（名称、类型、别名权重、工艺能力、量程、分辨率、封签、库存版本），每张有效签验卡出一条签验；与上一版相比退出可领状态的量具生成撤下记录（停用 retire、撤签 withdraw）。目录内容没有变化时不产生新版。

同步按版次进行。客户端先取最新版号和撤下记录，再取清单，逐条拉取记录并核对摘要后入库。同一版的词条、签验和撤下记录全部到齐才在一个事务里整版切换；拉到一半中断，旧版继续可查，重跑从缺的第一条继续。撤下记录收到即对当前生效版撤下该量具，不必等新版到齐；跨版补拉时撤下记录流会补齐跳过版次的停用和撤签。所有状态落在随身 SQLite 文件里，关掉重开照样生效。

版次只增不减。迟到的旧版记录（包括旧词条和旧签验）到达时被直接丢弃，不能把已经撤下的量具加回结果；量具恢复可领只能凭一个完整到齐的更新版次。重试安全：暂存记录按版次和记录号去重，已同步到最新版时再同步是空操作，不会重复收录。

离线检索只查普通量具（保护样品不出现在候选），按叫法和工艺召回后，再按授课要求逐项核对量程覆盖、分辨率、能力覆盖和签验有效期，打分口径与在线检索一致。被撤下的量具仍会列在不可用清单里并给出撤下原因。结果只用于找样：领用仍凭在线检索单和现场签验，随身目录不产生检索单，也不能办理预留、签领或归还。

## 命令

    python3 -m app --database ./data/service.sqlite3 call edition-publish --role admin
    python3 -m app --database ./data/service.sqlite3 pocket --catalog ./data/pocket.sqlite3 sync
    python3 -m app pocket --catalog ./data/pocket.sqlite3 search --body '{"query":"rabbet gauge","features":["depth","marking"],"day":"2026-12-20","low_mm":10,"high_mm":60,"precision_mm":0.2}'
    python3 -m app pocket --catalog ./data/pocket.sqlite3 status

`sync` 默认直连本地服务库；加 `--server-url` 和 `--token` 可经网关 HTTP 同步，`--batch` 控制每个事务拉取的条数，`--once` 只拉一批便于断续网络下多次推进。`edition-status`、`edition-manifest`、`edition-record`、`edition-removals` 对全部角色开放，供客户端拉取；只有 admin 能发布新版。
