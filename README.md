# 备尺

备尺为民俗木工实操课检索带实物封签的留样量具。搜索同时召回标题、别名和工艺能力匹配的量具，再按授课资质、物理量程、签验测次和当前占用筛出可以领用的工具。内场保护样品要求持有效保管资质，外出授课只能领普通样品。

## 本地运行

用 Python 3.11.2 运行下面的命令：

    python3 -m app demo
    python3 -m unittest
    python3 -m app seed
    python3 -m app call lesson-brief --role viewer --body '{"lesson":"LESSON-TRAVEL"}'
    python3 -m app call retrieve --role viewer --body '{"lesson":"LESSON-TRAVEL","query":"rabbet gauge","low_mm":10,"high_mm":60,"precision_mm":0.2}'

演示在独立临时数据库搜索普通样品，模拟封签抄错，完成领用，再将有损样品归还至检查队列。SQLite 真实持久化过程及借样规则见 [样品保管](docs/custody.md) 和 [检索和签验](docs/retrieval.md)。

## 随身目录

外出断网时携带离线只读目录。admin 发布目录版后，把记录同步到随身文件；同一版的词条和签验到齐才启用新版，中断时旧版继续可查，停用和撤签收到即撤出，重试不会重复收录。

    python3 -m app --database ./data/service.sqlite3 call edition-publish --role admin
    python3 -m app --database ./data/service.sqlite3 pocket --catalog ./data/pocket.sqlite3 sync
    python3 -m app pocket --catalog ./data/pocket.sqlite3 search --body '{"query":"rabbet gauge","features":["depth","marking"],"day":"2026-12-20","low_mm":10,"high_mm":60,"precision_mm":0.2}'
    python3 -m app pocket --catalog ./data/pocket.sqlite3 status

领用仍凭在线检索单和现场签验，随身目录只用于找样。同步与恢复语义见 [随身目录](docs/pocket.md)。

## 服务启动

    docker compose up -d --build --wait
    docker compose exec -T api python3 -m app seed
    curl -fsS http://127.0.0.1:18719/health
    docker compose exec -T api python3 -m unittest

网关接收 JSON 请求。先通过 POST /session 登录，再调用 POST /commands/retrieve。viewer 可查找适配样品，operator 可登记、签领和归还，admin 审核教师资格及标定单。参照 [HTTP 接口](docs/http.md) 和 [运行手册](docs/operating.md)。
