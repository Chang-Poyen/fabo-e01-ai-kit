#!/usr/bin/env python3
"""把舊 efrobot.db（user_version=8）的數據合併進新建的 efrobot.db（user_version=18）。

用法：python3 merge_db.py <新庫> <舊庫>
只複製兩邊都存在的列，用 INSERT OR IGNORE，衝突就跳過。
"""
import sqlite3
import sys

SKIP = {"sqlite_sequence", "android_metadata"}


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    new_path, old_path = sys.argv[1], sys.argv[2]

    con = sqlite3.connect(new_path)
    con.execute("ATTACH DATABASE ? AS old", (old_path,))

    new_tabs = [r[0] for r in con.execute(
        "SELECT name FROM main.sqlite_master WHERE type='table' ORDER BY name")]
    old_tabs = {r[0] for r in con.execute(
        "SELECT name FROM old.sqlite_master WHERE type='table'")}

    total = 0
    for t in new_tabs:
        if t not in old_tabs or t in SKIP:
            continue
        new_cols = [c[1] for c in con.execute(f"PRAGMA main.table_info('{t}')")]
        old_cols = [c[1] for c in con.execute(f"PRAGMA old.table_info('{t}')")]
        cols = [c for c in new_cols if c in old_cols]
        if not cols:
            print(f"{t}: 無共同列，跳過")
            continue
        collist = ", ".join(f'"{c}"' for c in cols)
        before = con.execute(f'SELECT COUNT(*) FROM main."{t}"').fetchone()[0]
        try:
            con.execute(f'INSERT OR IGNORE INTO main."{t}" ({collist}) '
                        f'SELECT {collist} FROM old."{t}"')
        except sqlite3.Error as e:
            print(f"{t}: 合併失敗 {e}")
            continue
        after = con.execute(f'SELECT COUNT(*) FROM main."{t}"').fetchone()[0]
        if after != before:
            print(f"{t}: {before} -> {after} (+{after - before})")
        total += after - before

    con.commit()
    ver = con.execute("PRAGMA user_version").fetchone()[0]
    ok = con.execute("PRAGMA integrity_check").fetchone()[0]
    con.close()
    print(f"\n合併 {total} 行；user_version={ver}；integrity={ok}")
    return 0 if ok == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
