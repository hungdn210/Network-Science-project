"""Recognize the replay files consumed by the existing private workflows."""

import csv
import json
import re

TOPIC = r"(?:israel_palestine|russia_ukraine)"
STAGE = r"(?:pilot|dev|dev_reliability|heldout|verify_[0-9]{4})"
CODER = r"(?:harry|teammate|coder_A|coder_B)"
PERSON = r"[A-Za-z][A-Za-z0-9-]{0,39}"
RQ2_SHEET = rf"{PERSON}__rq2__{TOPIC}__fill_column_position_hostility_context_sufficient"
INBOX_SHEET = (rf"{PERSON}__(?:{STAGE}__{TOPIC}__fill_column_label"
               rf"|topicality__{TOPIC}__fill_column_topical_yes_no)(?:\.completed)?\.csv")
RELATIVE_FILES = re.compile(
    rf"derived-tables/(?:pass2/(?:pass2_manifest\.json|(?:interactions|users)_{TOPIC}\.parquet)"
    rf"|manifests/failla_v3_t2_verified\.json"
    rf"|stance_keys/model/{TOPIC}/(?:predictions\.json|stance_{TOPIC}_tfidf_logreg\.parquet))"
    rf"|annotations/(?:stance_keys/{STAGE}/{TOPIC}/(?:sample\.json|(?:{CODER}_key|pre_adjudication)\.csv)"
    rf"|stance_sheets/{STAGE}/{TOPIC}/{CODER}\.completed\.csv"
    rf"|rq2_keys/{TOPIC}/(?:sample\.json|pre_adjudication\.json|{CODER}_key\.csv)"
    rf"|rq2_sheets/{TOPIC}/(?:{CODER}|{RQ2_SHEET})\.csv"
    rf"|inbox/{PERSON}/{INBOX_SHEET}"
    rf"|coding_returns/(?:pass2_manifest\.json|topicality_{TOPIC}(?:_key|\.completed)\.csv))"
)
DIGEST = r"[0-9a-f]{64}"
DISPLAY = rf"[prs]_{DIGEST}"
INTEGER = r"0|[1-9][0-9]{0,18}"
DECIMAL = r"(?:0|1)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?|[1-9][0-9]*(?:\.[0-9]+)?[eE]-[0-9]+"
SIDE = r"A|B|mixed|neutral|insufficient"
STRATUM = rf"cue_[AB]|strict|broad_only|superset_only|other|activity_[123]|(?:outside|unclear):(?:{SIDE}):activity_[123]"
RECOVERY = r"recovered|missing"
POSITION = r"agreement/support|disagreement/rebuttal|information-seeking|other|unclear"
YES_NO = r"yes|no"
VALUES = {
    "display_id": DISPLAY, "user": INTEGER, "actor": INTEGER, "target_author": INTEGER,
    "post_id": INTEGER, "source_post_id": INTEGER, "target_post_id": INTEGER,
    "stratum": STRATUM, "inclusion_probability": DECIMAL, "probability_a": DECIMAL,
    "side": SIDE, "label": SIDE, "harry": SIDE, "teammate": SIDE, "coder_A": SIDE, "coder_B": SIDE,
    "evidence_ids": rf"\[(?:(?:{INTEGER})(?:, (?:{INTEGER}))*)?\]",
    "draw": r"enrichment|random", "topical_yes_no": YES_NO,
    "layer": r"reply|quote", "cell": r"(?:reply|quote):(?:A→B|B→A|within)",
    "recovery_status": RECOVERY, "actor_text_status": RECOVERY,
    "position": POSITION, "hostility": rf"{YES_NO}|unclear", "context_sufficient": YES_NO,
    "text": r"", "actor_text": r"", "target_text": r"", "notes": r"",
}
STANCE_KEY = "display_id user evidence_ids stratum inclusion_probability"


def _native_csv(path, name):
    if "/stance_keys/" in name:
        if path.name == "pre_adjudication.csv":
            fields = "display_id coder_A coder_B"
        else:
            fields = STANCE_KEY + (" probability_a side" if "/heldout/" in name else "")
    elif "/stance_sheets/" in name or ("/inbox/" in name and "__fill_column_label" in path.name):
        fields = "display_id text label"
    elif "/rq2_keys/" in name:
        fields = ("display_id cell inclusion_probability layer source_post_id target_post_id actor target_author "
                  "recovery_status actor_text_status")
    elif "/rq2_sheets/" in name:
        fields = "display_id layer actor_text target_text recovery_status position hostility context_sufficient notes"
    elif path.name.endswith("_key.csv"):
        fields = "display_id post_id stratum draw inclusion_probability"
    else:
        fields = "display_id text topical_yes_no"
    header = fields.split()
    blank_sheet = "/rq2_sheets/" in name
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        actual = next(reader, [])
        if path.name == "pre_adjudication.csv" and actual == ["display_id", "harry", "teammate"]:
            header = actual
        if actual != header:
            raise ValueError(f"Unexpected private CSV schema: {name}")
        for line, row in enumerate(reader, 2):
            if len(row) != len(header) or any(
                    not re.fullmatch(VALUES[field], value)
                    and not (blank_sheet and not value and field in {"position", "hostility", "context_sufficient"})
                    for field, value in zip(header, row)):
                raise ValueError(f"Invalid private CSV value: {name}, row {line}")


PARQUET_FIELDS = {
    "interactions": "actor target_author layer target_post_id time time_kind flags source_post_id late_target",
    "users": ("user authored_english_posts authored_topical_posts outgoing_events incoming_events replies_sent "
              "quotes_sent reposts_sent replies_received quotes_received reposts_received evidence_posts evidence_post_ids"),
    "stance": "user side confidence evidence_ids",
}
PARQUET_STRING_VALUES = {
    "side": SIDE, "layer": r"reply|quote|repost", "time_kind": r"action|source_post",
    "flags": r"inherited_reply|inherited_quote|dual_action|self_edge|(?:invalid|missing)_[a-z_]+",
}


def _native_parquet(path, name):
    import pyarrow as pa
    from pyarrow.parquet import ParquetFile

    prefix = path.name.split("_")[0]
    try:
        with ParquetFile(path) as parquet:
            schema = parquet.schema_arrow
            if (set(schema.names) != set(PARQUET_FIELDS[prefix].split()) or len(schema.names) != len(set(schema.names))
                    or schema.metadata or set(parquet.metadata.metadata or {}) - {b"ARROW:schema"}):
                raise ValueError(f"Unexpected private Parquet schema: {name}")
            for field in schema:
                kind = field.type.value_type if pa.types.is_list(field.type) or pa.types.is_large_list(field.type) else field.type
                if field.metadata or not (pa.types.is_integer(kind) or pa.types.is_floating(kind)
                        or pa.types.is_boolean(kind) or (field.name in PARQUET_STRING_VALUES and pa.types.is_string(kind))):
                    raise ValueError(f"Unexpected private Parquet field type: {name}")
            columns = sorted(set(schema.names) & PARQUET_STRING_VALUES.keys())
            if columns:
                for batch in parquet.iter_batches(columns=columns):
                    for row in batch.to_pylist():
                        for field, value in row.items():
                            values = value if isinstance(value, list) else [value]
                            if any(not isinstance(item, str) or not re.fullmatch(PARQUET_STRING_VALUES[field], item)
                                   for item in values):
                                raise ValueError(f"Invalid private Parquet category: {name}")
    except (OSError, pa.ArrowException):
        raise ValueError(f"Cannot read private Parquet file: {name}") from None


def _rq2_snapshot(data, name):
    if (not isinstance(data, dict) or set(data) - {"coder_names"} != {"sample_sha256", "labels"}
            or not re.fullmatch(DIGEST, str(data["sample_sha256"]))
            or not isinstance(data["labels"], dict)
            or set(data["labels"]) not in ({"harry", "teammate"}, {"coder_A", "coder_B"})):
        raise ValueError(f"Unexpected RQ2 snapshot schema: {name}")
    if "coder_names" in data:
        names = data["coder_names"]
        if (not isinstance(names, dict) or names.keys() != {"coder_A", "coder_B"}
                or any(not isinstance(person, str) or not re.fullmatch(PERSON, person) for person in names.values())):
            raise ValueError(f"Unexpected RQ2 coder names: {name}")
    fields = {"position", "hostility", "context_sufficient", "notes"}
    for entries in data["labels"].values():
        if not isinstance(entries, dict) or any(
                not re.fullmatch(DISPLAY, key) or not isinstance(labels, dict) or set(labels) != fields
                or any(not isinstance(value, str) or not re.fullmatch(VALUES[field], value) for field, value in labels.items())
                for key, labels in entries.items()):
            raise ValueError(f"Invalid RQ2 snapshot entry: {name}")


def validate_native(path, name, *, raw_marker, raw_fields):
    if path.suffix == ".csv":
        _native_csv(path, name)
    elif path.suffix == ".parquet":
        _native_parquet(path, name)
    else:
        raw = path.read_text(encoding="utf-8-sig")
        data = json.loads(raw)
        if path.name == "pre_adjudication.json":
            _rq2_snapshot(data, name)
        elif raw_marker.search(raw) or raw_fields(data):
            raise ValueError(f"Possible text or platform identifier in private receipt: {name}")
