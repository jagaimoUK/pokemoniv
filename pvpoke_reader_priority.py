"""Build English Pokémon GO searches from an approved species catalog.

>>> rows = [{"read_id": "1", "species_id": "pikachu", "status": "confirmed"}]
>>> build_read_priority({"pikachu": "Pikachu", "eevee": "Eevee"}, rows, complete=True)
{'complete': True, 'candidates': [{'species_id': 'eevee', 'name': 'Eevee', 'confirmed_reads': 0}, {'species_id': 'pikachu', 'name': 'Pikachu', 'confirmed_reads': 1}], 'queries': ['Eevee,Pikachu'], 'omitted_species_ids': []}

Catalog dict keys and event species IDs match [a-z0-9_]{1,100}. Trimmed NFC
names allow Unicode letters, marks and numbers, spaces, dots, straight and
curly apostrophes, hyphens and ♀♂. At least one letter or number is required.
No form operators. Event dicts require a trimmed nonempty read_id (up to 100
characters), species_id and status (confirmed, pending or failed). Only unique
confirmed reads count. Conflicting confirmed IDs invalidate the whole read,
even across unknown species. Invalid inputs raise ValueError.

complete is a required bool. False validates the catalog and limits but skips
events and returns three empty lists. Integer limits exclude bool. Candidates
below min_reads (1..100) sort by count then ID. Queries greedily fit within
max_query_chars (1..512) Python characters including commas. Overlong names
and casefold collisions anywhere in the catalog stay listed as candidates
with their IDs in omitted_species_ids.
"""

from collections import Counter
import re
import unicodedata


def _check_species_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-z0-9_]{1,100}", value):
        raise ValueError("Invalid species_id")


def _normalize_name(value):
    if not isinstance(value, str):
        raise ValueError("Expected a species name")
    name = unicodedata.normalize("NFC", value.strip())
    has_letter_or_number = False
    for char in name:
        category = unicodedata.category(char)[0]
        if category in "LN":
            has_letter_or_number = True
        elif category != "M" and char not in " .'’-♀♂":
            raise ValueError("Invalid character in species name")
    if not has_letter_or_number:
        raise ValueError("Species name requires a letter or number")
    return name


def _confirmed_counts(events):
    try:
        rows = iter(events)
    except TypeError as exc:
        raise ValueError("Expected an iterable of events") from exc

    owners = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Expected an event dict")
        read_id = row.get("read_id")
        if not isinstance(read_id, str) or not 1 <= len(read_id.strip()) <= 100:
            raise ValueError("Invalid read_id")
        read_id = read_id.strip()
        species_id = row.get("species_id")
        _check_species_id(species_id)
        status = row.get("status")
        if not isinstance(status, str) or status not in ("confirmed", "pending", "failed"):
            raise ValueError("Invalid status")
        # None is permanent: later duplicates cannot undo a conflict.
        if status == "confirmed" and owners.setdefault(read_id, species_id) != species_id:
            owners[read_id] = None
    return Counter(owner for owner in owners.values() if owner is not None)


def build_read_priority(catalog, events, *, min_reads=3, max_query_chars=120, complete):
    """Return under-read species and bounded queries without modifying inputs."""
    if not isinstance(complete, bool) or not isinstance(catalog, dict):
        raise ValueError("Expected a boolean complete and a catalog dict")
    for limit, maximum in ((min_reads, 100), (max_query_chars, 512)):
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= maximum:
            raise ValueError(f"Expected an integer from 1 to {maximum}")

    names = {}
    for species_id, value in catalog.items():
        _check_species_id(species_id)
        names[species_id] = _normalize_name(value)

    result = {"complete": complete, "candidates": [], "queries": [], "omitted_species_ids": []}
    if not complete:
        return result

    counts = _confirmed_counts(events)
    frequencies = Counter(name.casefold() for name in names.values())
    candidates = sorted((counts[sid], sid) for sid in names if counts[sid] < min_reads)
    query = ""
    for count, sid in candidates:
        name = names[sid]
        result["candidates"].append({"species_id": sid, "name": name, "confirmed_reads": count})
        if frequencies[name.casefold()] > 1 or len(name) > max_query_chars:
            result["omitted_species_ids"].append(sid)
            continue
        if query and len(query) + 1 + len(name) > max_query_chars:
            result["queries"].append(query)
            query = ""
        query = f"{query},{name}" if query else name
    if query:
        result["queries"].append(query)
    return result
