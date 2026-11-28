"""Explicit storage selection; never silently initialize a missing database."""
import os, sqlite3, argparse
from pathlib import Path


def inspect_db(path):
    path = Path(path).resolve()
    with sqlite3.connect(path.as_uri() + '?mode=ro', uri=True) as conn:
        if conn.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise ValueError('数据库完整性检查失败')
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'contract', 'partner', 'user'} <= tables:
            raise ValueError('不是有效的贸易系统数据库')
        return {t: conn.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in ('contract','partner','user','payment','invoice','attachment') if t in tables}


def resolve_storage(base):
    base = Path(base).resolve()
    root = Path(os.environ.get('TRADE_DATA_DIR', str(base))).expanduser().resolve()
    db = root / 'trade.db'
    uploads = root / 'uploads'
    if db.is_file() and db.stat().st_size:
        counts = inspect_db(db)
        print('[数据目录]', root, '[记录数]', counts, flush=True)
        if not uploads.is_dir() and counts.get('attachment',0):
            raise SystemExit('附件目录缺失，请迁移完整 uploads 后重试：'+str(uploads))
    elif '--init-new' in __import__('sys').argv and not db.exists() and not (uploads.is_dir() and any(uploads.iterdir())):
        root.mkdir(parents=True, exist_ok=True)
        print('[明确初始化新数据库]', db, flush=True)
    else:
        raise SystemExit('未找到有效数据库：'+str(db)+'\n请复制旧电脑 trade.db 和 uploads，或设置 TRADE_DATA_DIR。仅全新部署可使用 python app.py --init-new。')
    uploads.mkdir(parents=True, exist_ok=True)
    return db, uploads

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='只读检查贸易系统数据库')
    parser.add_argument('directory', nargs='?', default=str(Path(__file__).resolve().parent))
    args = parser.parse_args()
    root = Path(args.directory).resolve()
    print('数据库:', root/'trade.db')
    print('记录数:', inspect_db(root/'trade.db'))
    with sqlite3.connect((root/'trade.db').as_uri()+'?mode=ro',uri=True) as conn:
        if 'attachment' in {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}:
            rows = conn.execute('SELECT id, stored FROM attachment').fetchall()
            missing = [i for i,s in rows if not s or not (root/'uploads'/s).is_file()]
            print('合同附件记录:',len(rows),'缺失:',len(missing),'缺失ID:',missing[:30])
