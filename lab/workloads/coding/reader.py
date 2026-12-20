"""Read Relay's newline-delimited journal from a stream of byte chunks."""
import json


def read_records(chunks):
    """Yield valid object records in arrival order."""
    for chunk in chunks:
        for line in chunk.split(b'\n'):
            try:
                record = json.loads(line.decode('utf-8'))
            except (UnicodeDecodeError, json.JSONDecodeError):
                continue
            if isinstance(record, dict):
                yield record
