"""Output helpers that reproduce what the Spark History Server's JSON writer emits.

The History Server serialises with Jackson (INDENT_OUTPUT, NON_ABSENT inclusion,
dates as yyyy-MM-dd'T'HH:mm:ss.SSS'GMT'), and the order of Scala `Map` and
`HashMap` entries follows Scala 2.13's hash layouts. Standard library only.
"""

import datetime
import json
from decimal import Decimal

EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)


class JDouble(float):
    """A value Jackson writes as a Java double (Double.toString)."""


def date(ms):
    """java.util.Date in the REST API's fixed GMT format."""
    d = EPOCH + datetime.timedelta(milliseconds=ms)
    return d.strftime("%Y-%m-%dT%H:%M:%S.") + "%03dGMT" % (d.microsecond // 1000)


def java_double(x):
    x = float(x)
    if x != x:
        return "NaN"
    if x in (float("inf"), float("-inf")):
        return "Infinity" if x > 0 else "-Infinity"
    if x == 0:
        return "-0.0" if str(x).startswith("-") else "0.0"
    sign = "-" if x < 0 else ""
    d = Decimal(repr(abs(x)))
    digits = "".join(map(str, d.as_tuple().digits)).rstrip("0") or "0"
    exp10 = d.adjusted()
    if 1e-3 <= abs(x) < 1e7:
        if exp10 >= 0:
            ip = digits[:exp10 + 1].ljust(exp10 + 1, "0")
            fp = digits[exp10 + 1:] or "0"
        else:
            ip = "0"
            fp = "0" * (-exp10 - 1) + digits
        return sign + ip + "." + fp
    return sign + digits[0] + "." + (digits[1:] or "0") + "E" + str(exp10)


def _scalar(v):
    if v is True:
        return "true"
    if v is False:
        return "false"
    if v is None:
        return "null"
    if isinstance(v, JDouble) or isinstance(v, float):
        s = java_double(v)
        return '"%s"' % s if s in ("NaN", "Infinity", "-Infinity") else s
    if isinstance(v, int):
        return str(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    raise TypeError(type(v))


def dumps(v, level=0):
    """Jackson's DefaultPrettyPrinter: objects indent by two, arrays stay inline."""
    if isinstance(v, dict):
        items = [(k, x) for k, x in v.items() if x is not None]
        if not items:
            return "{ }"
        pad = "  " * (level + 1)
        parts = ["\n" + pad + json.dumps(str(k), ensure_ascii=False) + " : " + dumps(x, level + 1)
                 for k, x in items]
        return "{" + ",".join(parts) + "\n" + "  " * level + "}"
    if isinstance(v, (list, tuple)):
        if not v:
            return "[ ]"
        return "[ " + ", ".join(dumps(x, level) for x in v) + " ]"
    return _scalar(v)


# ---------------------------------------------------------------- Scala hashing

def _i32(x):
    x &= 0xFFFFFFFF
    return x - (1 << 32) if x & 0x80000000 else x


def _u32(x):
    return x & 0xFFFFFFFF


def java_string_hash(s):
    b = s.encode("utf-16-be")
    h = 0
    for i in range(0, len(b), 2):
        h = (31 * h + ((b[i] << 8) | b[i + 1])) & 0xFFFFFFFF
    return _i32(h)


def scala_hash(key):
    """`key.##` for the key types the API uses: Int, Long and String."""
    if isinstance(key, str):
        return java_string_hash(key)
    k = int(key)
    if -(1 << 31) <= k < (1 << 31):
        return k
    k &= 0xFFFFFFFFFFFFFFFF
    return _i32(k ^ (k >> 32))


def improve_immutable(h):
    """scala.collection.Hashing.improve, used by immutable.HashMap and HashSet."""
    h = _i32(h + ~_i32(h << 9))
    h = _i32(h ^ (_u32(h) >> 14))
    h = _i32(h + _i32(h << 4))
    return _i32(h ^ (_u32(h) >> 10))


def _champ(entries, shift):
    """Iteration order of a CHAMP trie node: its own entries, then its sub-nodes, by bit position."""
    groups = {}
    for e in entries:
        groups.setdefault((_u32(e[0]) >> shift) & 31, []).append(e)
    payload, nodes = [], []
    for bit in sorted(groups):
        g = groups[bit]
        if len(g) == 1:
            payload.append(g[0])
        elif shift >= 30 or len({e[0] for e in g}) == 1:
            nodes.append(g)  # hash collision node: insertion order
        else:
            nodes.append(_champ(g, shift + 5))
    out = list(payload)
    for n in nodes:
        out.extend(n)
    return out


def scala_map_items(pairs):
    """Iteration order of an immutable Scala Map built from `pairs` (insertion order)."""
    seen = {}
    for k, v in pairs:
        seen[k] = v  # updating keeps the original position in Map1..Map4
    items = list(seen.items())
    if len(items) <= 4:
        return items
    entries = [(improve_immutable(scala_hash(k)), k, v) for k, v in items]
    return [(k, v) for _, k, v in _champ(entries, 0)]


def scala_set_items(values):
    seen = list(dict.fromkeys(values))
    if len(seen) <= 4:
        return seen
    return [k for k, _ in scala_map_items([(v, None) for v in seen])]


def mutable_hashmap_order(keys):
    """Iteration order of scala.collection.mutable.HashMap (2.13) after inserting `keys`."""
    size, cap = 0, 16
    seen = []
    for k in keys:
        if k in seen:
            continue
        if size + 1 >= cap * 0.75:
            cap *= 2
        seen.append(k)
        size += 1

    def imp(k):
        h = scala_hash(k)
        return _i32(h ^ (_u32(h) >> 16))
    return sorted(seen, key=lambda k: (_u32(imp(k)) & (cap - 1), imp(k)))


def java_str_key(s):
    """Java String.compareTo order (UTF-16 code units)."""
    return s.encode("utf-16-be")


# ---------------------------------------------------------------- MurmurHash3 (Scala 2.13)

def _rotl(x, r):
    x &= 0xFFFFFFFF
    return ((x << r) | (x >> (32 - r))) & 0xFFFFFFFF


def _mix_last(h, data):
    k = (data * 0xcc9e2d51) & 0xFFFFFFFF
    k = _rotl(k, 15)
    k = (k * 0x1b873593) & 0xFFFFFFFF
    return (h ^ k) & 0xFFFFFFFF


def _mix(h, data):
    h = _mix_last(h, data & 0xFFFFFFFF)
    h = _rotl(h, 13)
    return (h * 5 + 0xe6546b64) & 0xFFFFFFFF


def _avalanche(h):
    h &= 0xFFFFFFFF
    h ^= h >> 16
    h = (h * 0x85ebca6b) & 0xFFFFFFFF
    h ^= h >> 13
    h = (h * 0xc2b2ae35) & 0xFFFFFFFF
    h ^= h >> 16
    return _i32(h)


def _finalize(h, n):
    return _avalanche(h ^ n)


SEQ_SEED = None
PRODUCT_SEED = 0xcafebabe


def any_hash(v):
    """Scala `##` for the value types that occur in decoded event maps."""
    if isinstance(v, bool):
        return 1231 if v else 1237
    if isinstance(v, float):
        if v == int(v) and -(1 << 31) <= v < (1 << 31):
            return int(v)
        if v == int(v) and -(1 << 63) <= v < (1 << 63):
            return scala_hash(int(v))
        b = struct_double_bits(v)
        return _i32(b ^ (b >> 32))
    if isinstance(v, tuple):
        return product_hash(v)
    if isinstance(v, list):
        return list_hash(v)
    if isinstance(v, dict) and "__seq__" in v:
        return list_hash(v["__seq__"])
    return scala_hash(v)


def struct_double_bits(v):
    import struct
    return struct.unpack(">Q", struct.pack(">d", v))[0]


def list_hash(xs):
    seed = java_string_hash("Seq") & 0xFFFFFFFF
    h = seed
    n = 0
    state = diff = prev = initial = 0
    for x in xs:
        hv = any_hash(x)
        h = _mix(h, hv)
        if state == 0:
            initial, state = hv, 1
        elif state == 1:
            diff, state = _i32(hv - prev), 2
        elif state == 2:
            if diff != _i32(hv - prev) or diff == 0:
                state = 3
        prev = hv
        n += 1
    if state == 2:
        return _avalanche(_mix(_mix(_mix(seed, initial), diff), prev))
    return _finalize(h, n)


def product_hash(t, prefix="Tuple2"):
    h = PRODUCT_SEED
    h = _mix(h, java_string_hash(prefix))
    for x in t:
        h = _mix(h, any_hash(x))
    return _finalize(h, len(t))


def mutable_hashset_order(elems, hash_fn=any_hash):
    """Iteration order of scala.collection.mutable.HashSet (2.13) after adding `elems`."""
    cap = 16
    n = 0
    for _ in elems:
        if n + 1 >= cap * 0.75:
            cap *= 2
        n += 1

    def imp(e):
        h = hash_fn(e)
        return _i32(h ^ (_u32(h) >> 16))
    return sorted(elems, key=lambda e: (_u32(imp(e)) & (cap - 1), imp(e)))


def json_object_map(pairs, value_hash=None):
    """`json.properties.asScala.map(...).toMap`: a mutable HashSet of pairs, then an immutable Map."""
    if value_hash is None:
        def value_hash(v):
            return any_hash(v)
    order = mutable_hashset_order(list(pairs), lambda kv: product_hash((kv[0], value_hash(kv[1])), "Tuple2")
                                  if False else _pair_hash(kv, value_hash))
    return scala_map_items(order)


def _pair_hash(kv, value_hash):
    h = PRODUCT_SEED
    h = _mix(h, java_string_hash("Tuple2"))
    h = _mix(h, scala_hash(kv[0]))
    h = _mix(h, value_hash(kv[1]))
    return _finalize(h, 2)
