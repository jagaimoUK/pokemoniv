"""Local tournament-document intake; never pass source bytes or names to a vendor."""
from dataclasses import dataclass
import io
import re
import shutil
import tempfile
import time
import subprocess
import unicodedata

MAX_DOCUMENT = 5 * 1024 * 1024
MAX_PAGES = 12
MAX_TEXT = 128 * 1024
MAX_GROUPS = 24
_ID = re.compile(r"[a-z][a-z0-9_]{0,63}\Z")
_MOVE = re.compile(r"[A-Z][A-Z0-9_]{0,63}\Z")
_HEADER = re.compile(r"^(?:相手名|相手|opponent(?: name)?)\s*:\s*(.{1,80})$", re.I)
_NUMBER = re.compile(r"^\s*([1-6])[.)．、]\s*")
_NULL = {"", "?", "-", "不明", "unknown"}
_CP_TOKEN = r"(?:CP|C[ \t]+P)\s*:?\s*"
_CP_ONLY = re.compile(r"^"+_CP_TOKEN+r"([^\s()]*)$", re.I)
_CP_PREFIX = re.compile(r"^"+_CP_TOKEN+r"([^\s()]+)\s+(.+)$", re.I)
_CP_SUFFIX = re.compile(r"^(.+?)(?:\s*\("+_CP_TOKEN+r"([^\s()]*)\)|\s+"
                        +_CP_TOKEN+r"([^\s()]*))$", re.I)
_CP_NUMERIC = re.compile(r"[0-9]+\Z")
_CP_CONTINUATION = re.compile(r"(?:CP|C[ \t]+P)(?:[ \t]*:[ \t]*(.*)|[ \t]+(.+)|(?=[0-9?\-])(.+))?", re.I)


class DocumentIntakeError(ValueError):
    """Fixed error code only, safe to display without echoing user input."""


@dataclass(frozen=True)
class LocalOpponent:
    label: str
    slots: tuple
    source_pages: tuple
    uncertain: tuple
    observed_cps: tuple = ()


def _normalized(value):
    return unicodedata.normalize("NFKC", value).strip()


def _ocr_spacing(value):
    # Common Japanese OCR inserts spaces *inside* a name; no fuzzy matching
    # and no English word joining. The catalog still has to resolve uniquely.
    return re.sub(r"(?<=[ぁ-ゖァ-ヺ一-龯ー])\s+(?=[ぁ-ゖァ-ヺ一-龯ー])","",value)



def document_available():
    return all(shutil.which(cmd) for cmd in ("pdftotext","pdftoppm","tesseract","prlimit"))


def _image_dimensions(data, mime):
    if mime == "image/png":
        if len(data)<24 or data[12:16]!=b"IHDR":
            raise DocumentIntakeError("image_unreadable")
        return int.from_bytes(data[16:20],"big"),int.from_bytes(data[20:24],"big")
    cursor=2
    while cursor+4<=len(data):
        if data[cursor]!=255:
            break
        while cursor<len(data) and data[cursor]==255:
            cursor+=1
        if cursor+3>len(data):
            break
        marker=data[cursor]
        cursor+=1
        size=int.from_bytes(data[cursor:cursor+2],"big")
        if size<2 or cursor+size>len(data):
            break
        if marker in (192,193,194,195,197,198,199,201,202,203,205,206,207):
            if size<8:
                break
            return int.from_bytes(data[cursor+5:cursor+7],"big"),int.from_bytes(data[cursor+3:cursor+5],"big")
        if marker in (217,218):
            break
        cursor+=size
    raise DocumentIntakeError("image_unreadable")


def _local_output(cmd, data, run, *, deadline, timeout=10, limit=MAX_TEXT):
    remaining=min(timeout,deadline-time.monotonic())
    if remaining<=0:
        raise DocumentIntakeError("document_time_limit")
    try:
        if run is subprocess.run:
            limiter=shutil.which("prlimit")
            if not limiter:
                raise DocumentIntakeError("local_reader_unavailable")
            # A nameless RAM-backed output file + child file size limit
            # prevent a malformed parser result accumulating in Python memory.
            args=[limiter,"--as=805306368","--cpu=9","--core=0","--nofile=48",
                  "--fsize="+str(limit+1),"--",*cmd]
            with tempfile.TemporaryFile(dir="/dev/shm") as out:
                result=run(args,input=data,stdout=out,stderr=subprocess.DEVNULL,timeout=remaining,check=False)
                if out.tell()>limit:
                    raise DocumentIntakeError("document_text_limit" if limit==MAX_TEXT else "image_dimensions")
                out.seek(0)
                value=out.read(limit+1)
        else:
            result=run(cmd,input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                       timeout=remaining,check=False)
            value=result.stdout
    except FileNotFoundError:
        raise DocumentIntakeError("local_reader_unavailable") from None
    except subprocess.TimeoutExpired:
        raise DocumentIntakeError("document_time_limit") from None
    except OSError:
        raise DocumentIntakeError("local_read_failed") from None
    if result.returncode or type(value) is not bytes:
        raise DocumentIntakeError("local_read_failed")
    if len(value)>limit:
        raise DocumentIntakeError("document_text_limit" if limit==MAX_TEXT else "image_dimensions")
    return value


def checked_pages(raw, mime, *, run=subprocess.run, image_languages="eng+jpn",
                  scanned_pdf=False, _deadline=None):
    """Extract locally; no network or shell. Unsupported OCR fails visibly."""
    deadline=time.monotonic()+42 if _deadline is None else _deadline
    if type(raw) is not bytes or not raw or len(raw) > MAX_DOCUMENT:
        raise DocumentIntakeError("document_size")
    if mime == "application/pdf" and raw.startswith(b"%PDF-"):
        cmd = ["pdftotext", "-layout", "-enc", "UTF-8", "-l", str(MAX_PAGES + 1), "-", "-"]
    elif ((mime == "image/png" and raw.startswith(b"\x89PNG\r\n\x1a\n"))
          or (mime == "image/jpeg" and raw.startswith(b"\xff\xd8\xff"))):
        w,h=_image_dimensions(raw,mime)
        if w < 16 or h < 16 or w > 5000 or h > 5000 or w * h > 12_000_000:
            raise DocumentIntakeError("image_dimensions")
        # Pillow is optional: when absent, bytes still reach the local, bounded
        # OCR process only; no source bytes ever enter the returned projection.
        try:
            from PIL import Image
        except ImportError:
            pass
        else:
            try:
                image = Image.open(io.BytesIO(raw))
                clean = io.BytesIO()
                image.convert("RGB").save(clean, format="PNG")
                raw = clean.getvalue()
            except Exception:
                raise DocumentIntakeError("image_unreadable") from None
        cmd = ["tesseract", "stdin", "stdout", "-l", image_languages, "--psm", "6"]
    else:
        raise DocumentIntakeError("document_format")
    output = _local_output(cmd, raw, run, deadline=deadline)
    if len(output) > MAX_TEXT:
        raise DocumentIntakeError("document_text_limit")
    try:
        pages = output.decode("utf-8", errors="strict").split("\f")
    except UnicodeError:
        raise DocumentIntakeError("local_read_failed") from None
    if pages and not pages[-1].strip():
        pages.pop()
    if len(pages) > MAX_PAGES:
        raise DocumentIntakeError("document_page_limit")
    if scanned_pdf and mime == "application/pdf":
        blanks = [index + 1 for index, page in enumerate(pages) if not page.strip()]
        # A bounded number of raster OCR passes; do not silently drop the rest.
        if len(blanks) > 4:
            raise DocumentIntakeError("local_ocr_page_limit")
        for number in blanks:
            raster = _local_output(["pdftoppm", "-f", str(number), "-l", str(number),
                                    "-singlefile", "-scale-to", "1600", "-png", "-"],
                                   raw, run, deadline=deadline, timeout=8, limit=MAX_DOCUMENT)
            try:
                rendered = checked_pages(raster, "image/png", run=run, image_languages=image_languages, _deadline=deadline)
            except DocumentIntakeError as exc:
                if str(exc) != "needs_image_ocr":
                    raise
                rendered = []
            pages[number - 1] = "\n".join(rendered)
    if not pages or not any(p.strip() for p in pages):
        raise DocumentIntakeError("needs_image_ocr")
    if sum(map(len, pages)) > MAX_TEXT:
        raise DocumentIntakeError("document_text_limit")
    return pages


def _strip_observed_cp(cells, continued_cp=()):
    """Separate observed CP without shifting move/form positions."""
    rest, values = [], list(continued_cp)
    i = 0
    while i < len(cells):
        cell = cells[i]
        # A fixed-layout PDF may put CP and its number in separate columns.
        hit = _CP_ONLY.fullmatch(cell)
        # "CP" could also be the prefix of an unrelated token; only allow a
        # delimiter, a numeric value, or a marked unknown/misread OCR number.
        if hit and (hit[1] == "" or re.fullmatch(r"(?i)C\s*P(?:[\s:]|\d|[?\-]).*",cell)):
            value = hit[1]
            if not value and i+1 < len(cells) and re.fullmatch(r"[0-9OoIl?\-]+|不明|unknown", cells[i+1], re.I):
                i += 1
                value = cells[i]
            values.append(value)
        else:
            prefix, suffix = _CP_PREFIX.fullmatch(cell), _CP_SUFFIX.fullmatch(cell)
            if prefix and re.match(r"(?i)C\s*P(?:[\s:]|\d|[?\-])",cell):
                values.append(prefix[1])
                rest.append(prefix[2])
            elif suffix and re.search(r"(?i)\bC\s*P(?:[\s:]|\d|[?\-]|\)|$)",cell):
                values.append(suffix[2] if suffix[2] is not None else suffix[3])
                rest.append(suffix[1].strip())
            else:
                rest.append(cell)
        i += 1
    # A leading number may be a Pokédex index, not CP. Keep the remaining
    # cells but do not use that number as evidence for the observation.
    ambiguous_leading=len(rest)>=2 and _CP_NUMERIC.fullmatch(rest[0]) is not None
    if ambiguous_leading:
        rest.pop(0)
    # Final numeric column in the complete legacy roster layout, optionally
    # with an explicit form column, matches the existing CSV CP position.
    if len(rest) in (5,6) and _CP_NUMERIC.fullmatch(rest[-1]):
        values.append(rest.pop())
    if not values:
        return rest,None,"ambiguous_cp_column" if ambiguous_leading else None
    numbers = [int(v) for v in values if re.fullmatch(r"[0-9]{1,5}",v)]
    if len(numbers)!=len(values) or any(not 10<=v<=99999 for v in numbers):
        return rest,None,"unrecognized_cp"
    if len(set(numbers))!=1:
        return rest,None,"conflicting_cp"
    return rest,numbers[0],None


def _numbered_lines_with_cp(page):
    """Associate explicit CP-only lines with the preceding numbered row on this page."""
    lines = [line for raw in page.splitlines() if (line := _normalized(raw))]
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        values = []
        if _NUMBER.match(line):
            while i < len(lines) and (match := _CP_CONTINUATION.fullmatch(lines[i])):
                values.append(next((value for value in match.groups() if value is not None), ""))
                i += 1
        yield line, values


def roster_drafts(pages, *, species_lookup, move_lookup, legal_move, resolve_move=None):
    """Read explicitly marked opponent and six rows; no heading/side guessing."""
    if type(pages) not in (tuple, list) or not pages or len(pages) > MAX_PAGES:
        raise DocumentIntakeError("document_page_limit")
    if any(type(page) is not str for page in pages) or sum(map(len,pages)) > MAX_TEXT:
        raise DocumentIntakeError("document_text_limit")
    groups = []
    group = None
    for page_num, page in enumerate(pages, 1):
        for line, continued_cp in _numbered_lines_with_cp(page):
            header = _HEADER.fullmatch(line)
            if header is None and ":" in line:
                title,value=line.split(":",1)
                header=_HEADER.fullmatch(_ocr_spacing(title)+":"+value)
            if header:
                group = {"name": header[1], "rows": {}, "pages": set(), "notes": set(), "cp": {}}
                groups.append(group)
                if len(groups) > MAX_GROUPS:
                    raise DocumentIntakeError("document_opponent_limit")
                continue
            if re.match(r"^(?:自分(?:の編成)?|own(?: roster)?|my team)\s*:", line, re.I):
                group = None
                continue
            if not group or not (row := _NUMBER.match(line)):
                continue
            idx = int(row[1])
            group["pages"].add(page_num)
            if idx in group["rows"]:
                group["notes"].add((idx, "duplicate_slot"))
                group["rows"][idx] = None
                group["cp"].pop(idx,None)
                continue
            cells = [_normalized(x) for x in line[row.end():].split("|")]
            if len(cells)==1:
                cells=[_normalized(x) for x in re.split(r" {2,}|\t",cells[0])]
            cells,cp,cp_note=_strip_observed_cp(cells, continued_cp)
            if cp_note:
                group["notes"].add((idx,cp_note))
            if not 1 <= len(cells) <= 5:
                group["notes"].add((idx, "unrecognized_slot"))
                group["rows"][idx] = None
                continue
            if len(cells)==5:
                name,form,*moves=cells
                if form.casefold() in ("通常","ふつう","normal","standard","base"):
                    pokemon=species_lookup(name) or species_lookup(_ocr_spacing(name))
                else:
                    name,form=_ocr_spacing(name),_ocr_spacing(form)
                    # Explicit but unknown form never falls back to the base.
                    lookups={species_lookup(k) for k in (f"{name}({form})",
                        f"{name}（{form}）",f"{name} {form}",f"{name}_{form}")}
                    lookups.discard(None)
                    pokemon=next(iter(lookups)) if len(lookups)==1 else None
                cells=[name,*moves]
            else:
                pokemon = species_lookup(cells[0]) or species_lookup(_ocr_spacing(cells[0]))
            if type(pokemon) is not str or not _ID.fullmatch(pokemon):
                group["notes"].add((idx, "unrecognized_species_or_form"))
                group["rows"][idx] = None
                continue
            fields = [pokemon]
            for index in range(1, 4):
                key = cells[index] if index < len(cells) else ""
                move = None
                if key.casefold() not in _NULL:
                    move = resolve_move(pokemon,key,index==1) if resolve_move else move_lookup(key)
                    if move is None and _ocr_spacing(key)!=key:
                        clean=_ocr_spacing(key)
                        move=resolve_move(pokemon,clean,index==1) if resolve_move else move_lookup(clean)
                    if (type(move) is not str or not _MOVE.fullmatch(move)
                            or not legal_move(pokemon, move, index == 1)):
                        group["notes"].add((idx, "unrecognized_move_" + str(index)))
                        move = None
                fields.append(move)
            if fields[2] is not None and fields[2] == fields[3]:
                fields[3] = None
                group["notes"].add((idx, "duplicate_charged_move"))
            group["rows"][idx] = tuple(fields)
            if cp is not None:
                group["cp"][idx]=cp
    if not groups or not any(g["rows"] for g in groups):
        raise DocumentIntakeError("opponent_layout_unrecognized")
    return tuple(LocalOpponent(g["name"], tuple(g["rows"].get(i) for i in range(1, 7)),
                               tuple(sorted(g["pages"])), tuple(sorted(g["notes"])),
                               tuple(g["cp"].get(i) for i in range(1,7)))
                 for g in groups)


def vendor_candidates(drafts, *, known_species, legal_move):
    """Re-check canonical IDs; no opponent labels, page numbers, text or bytes."""
    result = []
    for ordinal, draft in enumerate(drafts, 1):
        if ordinal > MAX_GROUPS or type(draft) is not LocalOpponent or len(draft.slots) != 6:
            raise DocumentIntakeError("document_opponent_limit")
        slots = []
        for slot in draft.slots:
            if slot is None:
                slots.append(None)
                continue
            if type(slot) is not tuple or len(slot) != 4:
                raise DocumentIntakeError("document_candidate_shape")
            mon, *moves = slot
            if type(mon) is not str or not _ID.fullmatch(mon) or mon not in known_species:
                raise DocumentIntakeError("document_candidate_species")
            for index, move in enumerate(moves):
                if move is not None and (type(move) is not str or not _MOVE.fullmatch(move)
                                         or not legal_move(mon, move, index == 0)):
                    raise DocumentIntakeError("document_candidate_move")
            slots.append([mon, *moves])
        result.append({"opponent": ordinal, "slots": slots})
    if not any(any(group["slots"]) for group in result):
        raise DocumentIntakeError("document_candidates_empty")
    return {"schema": "pokemoniv-tournament-document-candidates-v1", "opponents": result}


PATH="/app-api/tournament-documents"


def preview_document(raw,mime,catalog,*,read=checked_pages):
    """Return local editable drafts and a physically separate vendor projection."""
    from pvpoke_tournament_registry import Invalid,RosterCatalog
    catalog=RosterCatalog(catalog)
    def species(raw):
        try:
            return catalog.resolve_species(raw)
        except Invalid:
            return None
    def resolve(mon,raw,fast):
        field="fast" if fast else "charged1"
        try:
            return catalog.slot({"species":mon,field:raw})[field]
        except Invalid:
            return None
    def legal(mon,move,fast):
        item=catalog.species.get(mon,{})
        return move in item.get("fastMoves" if fast else "chargedMoves",())
    pages=read(raw,mime,scanned_pdf=True)
    drafts=roster_drafts(pages,species_lookup=species,move_lookup=None,legal_move=legal,resolve_move=resolve)
    try:
        candidates=vendor_candidates(drafts,known_species=catalog.species,legal_move=legal)
    except DocumentIntakeError as exc:
        if str(exc)!="document_candidates_empty":
            raise
        candidates=None
    return {"drafts":[{"name":d.label,
            "slots":[({**dict(zip(("species","fast","charged1","charged2"),slot)),
                       **({"cp":d.observed_cps[i]} if d.observed_cps[i] is not None else {})} if slot else None)
                     for i,slot in enumerate(d.slots)],
            "pages":list(d.source_pages),"issues":[{"slot":i,"reason":reason} for i,reason in d.uncertain]}
            for d in drafts], "candidates":candidates}
