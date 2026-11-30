"""Lightweight in-memory PyMongo test double supporting queries, aggregations, and transactions."""
import copy
import re
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Dict, List, Optional
from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError


def _get_nested(doc: Dict[str, Any], path: str, default: Any = None) -> Any:
    cur: Any = doc
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def _set_nested(doc: Dict[str, Any], path: str, value: Any) -> None:
    parts = path.split(".")
    cur = doc
    for part in parts[:-1]:
        if part not in cur or not isinstance(cur[part], dict):
            cur[part] = {}
        cur = cur[part]
    cur[parts[-1]] = value


def _matches_expr(val: Any, cond: Dict[str, Any]) -> bool:
    if "$regex" in cond:
        flags = re.IGNORECASE if "i" in cond.get("$options", "") else 0
        return val is not None and re.search(cond["$regex"], str(val), flags) is not None
    if "$in" in cond:
        return val in cond["$in"]
    if "$nin" in cond:
        return val not in cond["$nin"]
    if "$ne" in cond:
        return val != cond["$ne"]
    if "$gt" in cond and not (val is not None and val > cond["$gt"]):
        return False
    if "$gte" in cond and not (val is not None and val >= cond["$gte"]):
        return False
    if "$lt" in cond and not (val is not None and val < cond["$lt"]):
        return False
    if "$lte" in cond and not (val is not None and val <= cond["$lte"]):
        return False
    if "$type" in cond:
        expected = cond["$type"]
        if expected == "string" and not isinstance(val, str):
            return False
    return True


def matches_filter(doc: Dict[str, Any], flt: Optional[Dict[str, Any]]) -> bool:
    if not flt:
        return True
    for k, v in flt.items():
        if k == "$and":
            if not all(matches_filter(doc, sub) for sub in v):
                return False
        elif k == "$or":
            if not any(matches_filter(doc, sub) for sub in v):
                return False
        else:
            doc_val = _get_nested(doc, k)
            if isinstance(v, dict):
                if not _matches_expr(doc_val, v):
                    return False
            elif doc_val != v:
                return False
    return True


def _eval_agg_expr(doc: Dict[str, Any], expr: Any) -> Any:
    if isinstance(expr, str):
        if expr.startswith("$"):
            return _get_nested(doc, expr[1:])
        return expr
    if not isinstance(expr, dict):
        return expr
    if "$eq" in expr:
        a, b = expr["$eq"]
        return _eval_agg_expr(doc, a) == _eval_agg_expr(doc, b)
    if "$ne" in expr:
        a, b = expr["$ne"]
        return _eval_agg_expr(doc, a) != _eval_agg_expr(doc, b)
    if "$in" in expr:
        a, b = expr["$in"]
        return _eval_agg_expr(doc, a) in _eval_agg_expr(doc, b)
    if "$and" in expr:
        return all(_eval_agg_expr(doc, x) for x in expr["$and"])
    if "$or" in expr:
        return any(_eval_agg_expr(doc, x) for x in expr["$or"])
    if "$not" in expr:
        inner = expr["$not"]
        target = inner[0] if isinstance(inner, list) else inner
        return not _eval_agg_expr(doc, target)
    if "$cond" in expr:
        cond, t_val, f_val = expr["$cond"]
        return _eval_agg_expr(doc, t_val) if _eval_agg_expr(doc, cond) else _eval_agg_expr(doc, f_val)
    if "$subtract" in expr:
        a, b = expr["$subtract"]
        return (_eval_agg_expr(doc, a) or 0) - (_eval_agg_expr(doc, b) or 0)
    if "$add" in expr:
        return sum((_eval_agg_expr(doc, x) or 0) for x in expr["$add"])
    if "$ifNull" in expr:
        val, fallback = expr["$ifNull"]
        res = _eval_agg_expr(doc, val)
        return _eval_agg_expr(doc, fallback) if res is None else res
    if "$gt" in expr:
        a, b = expr["$gt"]
        av, bv = _eval_agg_expr(doc, a), _eval_agg_expr(doc, b)
        return av is not None and bv is not None and av > bv
    if "$max" in expr and isinstance(expr["$max"], list):
        return max(_eval_agg_expr(doc, x) for x in expr["$max"])
    return expr


def _run_pipeline(docs: List[Dict[str, Any]], pipeline: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows = [copy.deepcopy(d) for d in docs]
    for stage in pipeline:
        if "$match" in stage:
            rows = [r for r in rows if matches_filter(r, stage["$match"])]
        elif "$project" in stage:
            proj = stage["$project"]
            next_rows = []
            for r in rows:
                out = {}
                for k, spec in proj.items():
                    if spec == 1:
                        out[k] = r.get(k)
                    elif spec != 0:
                        out[k] = _eval_agg_expr(r, spec)
                next_rows.append(out)
            rows = next_rows
        elif "$group" in stage:
            spec = stage["$group"]
            id_expr = spec["_id"]
            groups: Dict[Any, List[Dict[str, Any]]] = {}
            group_keys: Dict[Any, Any] = {}
            for r in rows:
                if id_expr is None:
                    raw_gk = None
                    hash_gk = None
                elif isinstance(id_expr, dict) and not any(k.startswith("$") for k in id_expr):
                    raw_gk = {k: _eval_agg_expr(r, v) for k, v in id_expr.items()}
                    hash_gk = tuple(sorted(raw_gk.items()))
                else:
                    raw_gk = _eval_agg_expr(r, id_expr)
                    hash_gk = raw_gk
                group_keys[hash_gk] = raw_gk
                groups.setdefault(hash_gk, []).append(r)
            next_rows = []
            for hash_gk, items in groups.items():
                out = {"_id": group_keys[hash_gk]}
                for field, acc in spec.items():
                    if field == "_id":
                        continue
                    if "$sum" in acc:
                        out[field] = sum((_eval_agg_expr(item, acc["$sum"]) or 0) for item in items)
                    elif "$max" in acc:
                        vals = [
                            _eval_agg_expr(item, acc["$max"])
                            for item in items
                            if _eval_agg_expr(item, acc["$max"]) is not None
                        ]
                        out[field] = max(vals) if vals else None
                next_rows.append(out)
            rows = next_rows
        elif "$sort" in stage:
            for key, direction in reversed(list(stage["$sort"].items())):
                rows.sort(key=lambda r: (r.get(key) is None, r.get(key)), reverse=(direction < 0))
        elif "$limit" in stage:
            rows = rows[: stage["$limit"]]
        elif "$facet" in stage:
            rows = [{k: _run_pipeline(rows, sub) for k, sub in stage["$facet"].items()}]
    return rows


class InMemoryCursor:
    def __init__(self, docs: List[Dict[str, Any]]):
        self._docs = docs

    def sort(self, key_or_list, direction: Optional[int] = None):
        specs = [(key_or_list, direction or 1)] if isinstance(key_or_list, str) else list(key_or_list)
        for key, dir_val in reversed(specs):
            self._docs.sort(
                key=lambda d: (d.get(key) is None, d.get(key) if d.get(key) is not None else ""),
                reverse=(dir_val < 0),
            )
        return self

    def limit(self, count: int):
        self._docs = self._docs[:count]
        return self

    def __iter__(self):
        return iter(self._docs)


class InMemoryCollection:
    def __init__(self, name: str):
        self.name = name
        self.docs: List[Dict[str, Any]] = []
        self.indexes: List[Any] = []

    def find_one(self, query: Dict[str, Any], projection: Dict[str, int] = None, session=None):
        for doc in self.docs:
            if matches_filter(doc, query):
                return copy.deepcopy(doc)
        return None

    def find(self, query: Dict[str, Any] = None, projection: Dict[str, int] = None, session=None):
        matched = [copy.deepcopy(d) for d in self.docs if matches_filter(d, query)]
        return InMemoryCursor(matched)

    def count_documents(self, query: Dict[str, Any], session=None) -> int:
        return sum(1 for d in self.docs if matches_filter(d, query))

    def insert_one(self, doc: Dict[str, Any], session=None):
        stored = copy.deepcopy(doc)
        stored.setdefault("_id", ObjectId())
        for existing in self.docs:
            if existing.get("_id") == stored["_id"]:
                raise DuplicateKeyError("Duplicate _id")
            if "id" in stored and existing.get("id") == stored["id"]:
                raise DuplicateKeyError("Duplicate id")
        self.docs.append(stored)
        return stored["_id"]

    def update_one(self, query: Dict[str, Any], update: Dict[str, Any], upsert: bool = False, session=None):
        for doc in self.docs:
            if matches_filter(doc, query):
                self._apply_update(doc, update)
                return
        if upsert:
            new_doc = dict(query)
            if "$setOnInsert" in update:
                new_doc.update(copy.deepcopy(update["$setOnInsert"]))
            self._apply_update(new_doc, update)
            self.docs.append(new_doc)

    def update_many(self, query: Dict[str, Any], update: Dict[str, Any], session=None):
        for doc in self.docs:
            if matches_filter(doc, query):
                self._apply_update(doc, update)

    def delete_one(self, query: Dict[str, Any], session=None):
        for idx, doc in enumerate(self.docs):
            if matches_filter(doc, query):
                self.docs.pop(idx)
                return

    def delete_many(self, query: Dict[str, Any], session=None):
        self.docs = [d for d in self.docs if not matches_filter(d, query)]

    def find_one_and_update(
        self, query: Dict[str, Any], update: Dict[str, Any], upsert: bool = False, return_document=None, session=None
    ):
        target = None
        for doc in self.docs:
            if matches_filter(doc, query):
                target = doc
                break
        if target is None:
            if not upsert:
                return None
            target = dict(query)
            target.setdefault("seq", 0)
            self.docs.append(target)
        before = copy.deepcopy(target)
        self._apply_update(target, update)
        return copy.deepcopy(target) if return_document == ReturnDocument.AFTER else before

    @staticmethod
    def _apply_update(doc: Dict[str, Any], update: Dict[str, Any]) -> None:
        for k, v in update.get("$set", {}).items():
            _set_nested(doc, k, copy.deepcopy(v))
        for k, inc_val in update.get("$inc", {}).items():
            cur = _get_nested(doc, k, 0) or 0
            _set_nested(doc, k, cur + inc_val)
        for k, max_val in update.get("$max", {}).items():
            cur = _get_nested(doc, k, None)
            if cur is None or max_val > cur:
                _set_nested(doc, k, copy.deepcopy(max_val))

    def replace_one(self, query: Dict[str, Any], replacement: Dict[str, Any], upsert: bool = False, session=None):
        stored = copy.deepcopy(replacement)
        for idx, doc in enumerate(self.docs):
            if matches_filter(doc, query):
                if "_id" not in stored and "_id" in doc:
                    stored["_id"] = doc["_id"]
                self.docs[idx] = stored
                return
        if upsert:
            stored.setdefault("_id", ObjectId())
            for existing in self.docs:
                if existing.get("_id") == stored["_id"]:
                    raise DuplicateKeyError("Duplicate _id")
                if "id" in stored and existing.get("id") == stored["id"]:
                    raise DuplicateKeyError("Duplicate id")
            self.docs.append(stored)

    def bulk_write(self, requests: List[Any], ordered: bool = True, session=None):
        from pymongo import InsertOne, ReplaceOne, UpdateOne

        upserted = 0
        matched = 0
        inserted = 0
        for req in requests:
            if isinstance(req, ReplaceOne):
                before_len = len(self.docs)
                self.replace_one(req._filter, req._doc, upsert=bool(req._upsert), session=session)
                if len(self.docs) > before_len:
                    upserted += 1
                else:
                    matched += 1
            elif isinstance(req, InsertOne):
                self.insert_one(req._doc, session=session)
                inserted += 1
            elif isinstance(req, UpdateOne):
                before_len = len(self.docs)
                self.update_one(req._filter, req._doc, upsert=bool(req._upsert), session=session)
                if len(self.docs) > before_len:
                    upserted += 1
                else:
                    matched += 1
            else:
                raise NotImplementedError(f"Unsupported bulk_write op in InMemoryCollection: {type(req)}")

        class _BulkResult:
            def __init__(self, ins, mat, ups):
                self.inserted_count = ins
                self.matched_count = mat
                self.upserted_count = ups

        return _BulkResult(inserted, matched, upserted)

    def distinct(self, key: str, query: Optional[Dict[str, Any]] = None, session=None) -> List[Any]:
        seen = []
        for doc in self.docs:
            if matches_filter(doc, query):
                val = _get_nested(doc, key)
                if val is not None and val not in seen:
                    seen.append(val)
        return seen

    def create_indexes(self, indexes):
        self.indexes.extend(indexes)

    def aggregate(self, pipeline: List[Dict[str, Any]], session=None):
        return _run_pipeline(self.docs, pipeline)


class InMemoryMongoDB:
    def __init__(self, name: str = "test"):
        self.name = name
        self.collections: Dict[str, InMemoryCollection] = {}
        self.validators: Dict[str, Dict[str, Any]] = {}

    def __getitem__(self, name: str) -> InMemoryCollection:
        if name not in self.collections:
            self.collections[name] = InMemoryCollection(name)
        return self.collections[name]

    def __getattr__(self, name: str) -> InMemoryCollection:
        return self[name]

    def list_collection_names(self) -> List[str]:
        return list(self.collections.keys())

    def create_collection(self, name: str, **kwargs):
        col = self[name]
        if "validator" in kwargs:
            self.validators[name] = kwargs["validator"]
        return col

    def command(self, cmd: Any):
        if isinstance(cmd, dict) and "collMod" in cmd:
            self.validators[cmd["collMod"]] = cmd["validator"]
        return {"ok": 1}


class _InMemorySession:
    def __init__(self, client: "InMemoryMongoClient"):
        self._client = client

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        return False

    @contextmanager
    def start_transaction(self):
        snapshot = {name: copy.deepcopy(db.collections) for name, db in self._client.dbs.items()}
        try:
            yield self
        except Exception:
            for name, cols in snapshot.items():
                self._client.dbs[name].collections = cols
            raise


class InMemoryMongoClient:
    def __init__(self):
        self.dbs: Dict[str, InMemoryMongoDB] = {}

    def __getitem__(self, name: str) -> InMemoryMongoDB:
        if name not in self.dbs:
            self.dbs[name] = InMemoryMongoDB(name)
        return self.dbs[name]

    def start_session(self):
        return _InMemorySession(self)

    def close(self):
        pass
