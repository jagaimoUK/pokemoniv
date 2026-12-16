"""Local tournament-document intake; never pass source bytes or names to a vendor."""
from dataclasses import dataclass
import io
import re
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


class DocumentIntakeError(ValueError):
    """Fixed error code only, safe to display without echoing user input."""


@dataclass(frozen=True)
class LocalOpponent:
    label: str
    slots: tuple
    source_pages: tuple
    uncertain: tuple


def _normalized(value):
    return unicodedata.normalize("NFKC", value).strip()


def _local_output(cmd, data, run, *, timeout=14):
    try:
        result = run(cmd, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                     timeout=timeout, check=False)
    except FileNotFoundError:
        raise DocumentIntakeError("local_reader_unavailable") from None
    except (OSError, subprocess.TimeoutExpired):
        raise DocumentIntakeError("local_read_failed") from None
    if result.returncode or type(result.stdout) is not bytes:
        raise DocumentIntakeError("local_read_failed")
    return result.stdout


def checked_pages(raw, mime, *, run=subprocess.run, image_languages="eng+jpn",
                  scanned_pdf=False):
    """Extract locally; no network or shell. Unsupported OCR fails visibly."""
    if type(raw) is not bytes or not raw or len(raw) > MAX_DOCUMENT:
        raise DocumentIntakeError("document_size")
    if mime == "application/pdf" and raw.startswith(b"%PDF-"):
        cmd = ["pdftotext", "-layout", "-enc", "UTF-8", "-l", str(MAX_PAGES + 1), "-", "-"]
    elif ((mime == "image/png" and raw.startswith(b"\x89PNG\r\n\x1a\n"))
          or (mime == "image/jpeg" and raw.startswith(b"\xff\xd8\xff"))):
        try:
            from PIL import Image
            image = Image.open(io.BytesIO(raw))
            w, h = image.size
            if w < 16 or h < 16 or w > 5000 or h > 5000 or w * h > 12_000_000:
                raise DocumentIntakeError("image_dimensions")
            clean = io.BytesIO()
            image.convert("RGB").save(clean, format="PNG")
            raw = clean.getvalue()
        except DocumentIntakeError:
            raise
        except Exception:
            raise DocumentIntakeError("image_unreadable") from None
        cmd = ["tesseract", "stdin", "stdout", "-l", image_languages, "--psm", "6"]
    else:
        raise DocumentIntakeError("document_format")
    output = _local_output(cmd, raw, run)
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
                                   raw, run, timeout=8)
            try:
                rendered = checked_pages(raster, "image/png", run=run, image_languages=image_languages)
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


def roster_drafts(pages, *, species_lookup, move_lookup, legal_move):
    """Read explicitly marked opponent and six rows; no heading/side guessing."""
    if type(pages) not in (tuple, list) or not pages or len(pages) > MAX_PAGES:
        raise DocumentIntakeError("document_page_limit")
    if any(type(page) is not str for page in pages) or sum(map(len,pages)) > MAX_TEXT:
        raise DocumentIntakeError("document_text_limit")
    groups = []
    group = None
    for page_num, page in enumerate(pages, 1):
        for raw in page.splitlines():
            line = _normalized(raw)
            header = _HEADER.fullmatch(line)
            if header:
                group = {"name": header[1], "rows": {}, "pages": set(), "notes": set()}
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
                continue
            cells = [_normalized(x) for x in line[row.end():].split("|")]
            if not 1 <= len(cells) <= 4:
                group["notes"].add((idx, "unrecognized_slot"))
                group["rows"][idx] = None
                continue
            pokemon = species_lookup(cells[0])
            if type(pokemon) is not str or not _ID.fullmatch(pokemon):
                group["notes"].add((idx, "unrecognized_species_or_form"))
                group["rows"][idx] = None
                continue
            fields = [pokemon]
            for index in range(1, 4):
                key = cells[index] if index < len(cells) else ""
                move = None
                if key.casefold() not in _NULL:
                    move = move_lookup(key)
                    if (type(move) is not str or not _MOVE.fullmatch(move)
                            or not legal_move(pokemon, move, index == 1)):
                        group["notes"].add((idx, "unrecognized_move_" + str(index)))
                        move = None
                fields.append(move)
            if fields[2] is not None and fields[2] == fields[3]:
                fields[3] = None
                group["notes"].add((idx, "duplicate_charged_move"))
            group["rows"][idx] = tuple(fields)
    if not groups or not any(g["rows"] for g in groups):
        raise DocumentIntakeError("opponent_layout_unrecognized")
    return tuple(LocalOpponent(g["name"], tuple(g["rows"].get(i) for i in range(1, 7)),
                               tuple(sorted(g["pages"])), tuple(sorted(g["notes"])))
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

