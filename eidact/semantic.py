"""The semantic layer's query engine.

A request names metrics and dimensions from semantic/metrics.yml; the engine
writes the SQL, runs it, and returns the numbers with the SQL it ran and how
fresh the data is. Callers never send SQL, which is what keeps every screen
and Eido on the same definitions, and lets the engine apply each user's
data scope (a store manager only ever sees their own store).

    query(con, metrics=["shelves_stocked"], by=["region"],
          where={"category": "Baby care"}, last_days=14)
"""
from dataclasses import dataclass, field

from .db import load_yaml, rows


class QueryError(ValueError):
    pass


@dataclass
class Request:
    metrics: list[str]
    by: list[str] = field(default_factory=list)
    where: dict = field(default_factory=dict)
    last_days: int | None = None
    order_by: str | None = None
    descending: bool = True
    limit: int = 200


def catalog() -> dict:
    return load_yaml("semantic/metrics.yml")


def compile_sql(req: Request, scope: dict | None = None, model: dict | None = None):
    m = model or catalog()
    if not req.metrics:
        raise QueryError("Ask for at least one metric")
    unknown = [x for x in req.metrics if x not in m["metrics"]]
    if unknown:
        raise QueryError(f"Unknown metric: {', '.join(unknown)}")
    sources = {m["metrics"][x]["source"] for x in req.metrics}
    if len(sources) > 1:
        raise QueryError("These metrics come from different tables; ask for them separately")
    src_name = sources.pop()
    src = m["sources"][src_name]
    time_col = src.get("time_column")

    links_needed, select, group = set(), [], []
    for d in req.by + list(req.where):
        if d not in m["dimensions"]:
            raise QueryError(f"Unknown dimension: {d}")
        dim = m["dimensions"][d]
        if dim.get("time") and not time_col:
            raise QueryError(f"{m['metrics'][req.metrics[0]]['label']} is a snapshot of today, so it has no {d}")
        if dim.get("link") and dim["link"] not in src["links"]:
            raise QueryError(f"{dim['label']} is not available for {src_name} metrics")
        if dim.get("link"):
            links_needed.add(dim["link"])

    def col(d):
        return m["dimensions"][d]["column"].replace("{time}", time_col or "")

    for d in req.by:
        select.append(f"{col(d)} AS {d}")
        group.append(col(d))
    for x in req.metrics:
        select.append(f"{m['metrics'][x]['sql']} AS {x}")

    where_sql, params = [], []
    for d, v in req.where.items():
        vals = v if isinstance(v, list) else [v]
        where_sql.append(f"{col(d)} IN ({', '.join('?' for _ in vals)})")
        params += vals
    if req.last_days:
        if not time_col:
            raise QueryError("This metric is a snapshot of today, so it has no date range")
        where_sql.append(f"f.{time_col} > (SELECT max({time_col}) FROM {src['table']}) - INTERVAL {int(req.last_days)} DAY")

    # Data scope from the user's role, applied whatever they asked for.
    for key, val in (scope or {}).items():
        if key == "store_code":
            if "store" not in src["links"]:
                raise QueryError("This metric is not available for your role")
            where_sql.append("f.store_code = ?")
            params.append(val)

    supplier_key = "f.supplier_code" if src_name == "delivery" else "product.supplier_code"
    if "supplier" in links_needed and src_name != "delivery":
        links_needed.add("product")
    joins = [m["joins"][j].replace("{supplier_key}", supplier_key) for j in ("store", "product", "supplier") if j in links_needed]

    sql = f"SELECT {', '.join(select)}\nFROM {src['table']} f"
    if joins:
        sql += "\n" + "\n".join(joins)
    if where_sql:
        sql += "\nWHERE " + "\n  AND ".join(where_sql)
    if group:
        sql += "\nGROUP BY " + ", ".join(group)
    order = req.order_by or req.metrics[0]
    if order not in req.metrics + req.by:
        raise QueryError(f"Cannot sort by {order}")
    sql += f"\nORDER BY {order} {'DESC' if req.descending else 'ASC'} NULLS LAST\nLIMIT {int(min(req.limit, 1000))}"
    return sql, params, src_name, src


def query(con, req: Request, scope: dict | None = None) -> dict:
    model = catalog()
    sql, params, src_name, src = compile_sql(req, scope, model)
    data = rows(con, sql, params)
    fresh = rows(con, f"""SELECT file, max(loaded_at) AS loaded_at, max(file_modified) AS file_modified
                          FROM meta.loads WHERE file IN ({', '.join('?' for _ in src['files'])}) GROUP BY file""",
                 src["files"])
    as_of = None
    if src.get("time_column"):
        as_of = con.execute(f"SELECT max({src['time_column']}) FROM {src['table']}").fetchone()[0]
    elif src_name == "position":
        as_of = con.execute("SELECT max(as_of) FROM app.position").fetchone()[0]
    return {
        "metrics": {x: {k: model["metrics"][x][k] for k in ("label", "description", "format")} for x in req.metrics},
        "dimensions": {d: model["dimensions"][d]["label"] for d in req.by},
        "rows": data,
        "sql": sql,
        "params": params,
        "source": src_name,
        "as_of": str(as_of) if as_of else None,
        "freshness": fresh,
        "scoped_to": scope or None,
    }
