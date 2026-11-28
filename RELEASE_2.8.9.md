# 数据迁移修复
关闭旧电脑程序，完整复制 trade.db、uploads 及仍存在的 SQLite WAL/SHM/journal 文件（不要混用不同数据库的关联文件）。先备份新旧目录。默认读取 app.py 同级数据；也可在 CMD 执行 `set "TRADE_DATA_DIR=D:\TradeData"` 后 `python app.py`。目录内须有 trade.db 和 uploads。启动时打印实际路径及记录数，不再静默创建空库。全新部署才使用 `python app.py --init-new`。`python storage.py "D:\TradeData"` 可只读检查数据库及合同附件。若记录数正常但页面为空，使用原管理员账号检查权限。未包含用户历史数据，不自动覆盖、合并或重建旧数据库。关闭 Flask debug。
