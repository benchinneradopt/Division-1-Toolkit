"""Script Console: run short Python snippets against the game data.

Inside a script you have:
  archive   the main archive (archive.names, archive.read(name), archive.read_text(name), archive.search(regex))
  configs   the config index (configs.find(...), configs.field_search(...), configs.resolved(block_id), ...)
  juice     parse_juice(text) -> Blocks (.type .name .parent .fields .children)
  table(rows, columns=None, title=None)   show a table (rows = list of dicts or lists)
  print(...)                              show text
  api       the full plugin API
"""
import time
import traceback

from dtcore.juice import parse_juice


def register(api):
    def run(b):
        code = b.get("code") or ""
        if len(code) > 100000:
            raise ValueError("script too long")

        def job(progress):
            out, tables = [], []

            def p(*args, **kw):
                out.append(kw.get("sep", " ").join(str(a) for a in args))

            def table(rows, columns=None, title=None):
                rows = list(rows)[:20000]
                if rows and isinstance(rows[0], dict):
                    columns = columns or list(dict.fromkeys(k for r in rows[:500] for k in r))
                    rows = [[r.get(c) for c in columns] for r in rows]
                columns = columns or ["col%d" % (i + 1) for i in range(len(rows[0]) if rows else 0)]
                tables.append({"title": title or "", "columns": [str(c) for c in columns],
                               "rows": [[("" if v is None else v if isinstance(v, (int, float)) else str(v)) for v in r] for r in rows]})

            class LazyConfigs:
                def __getattr__(self, name):
                    return getattr(api.configs().ensure(progress), name)

            ns = {"api": api, "archive": api.archive(), "configs": LazyConfigs(), "juice": parse_juice,
                  "table": table, "print": p, "__name__": "__script__"}
            t0 = time.time()
            try:
                exec(compile(code, "<script>", "exec"), ns)
                err = None
            except Exception:
                err = traceback.format_exc(limit=4).replace('File "<script>"', "script")
            return {"output": "\n".join(out)[-200000:], "tables": tables, "error": err, "seconds": round(time.time() - t0, 2)}
        return api.job(job)

    api.route("POST", "run", run)
