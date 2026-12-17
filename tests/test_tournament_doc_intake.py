import io
import json
from types import SimpleNamespace
import unittest

from pvpoke_tournament_doc_intake import (
    checked_pages, roster_drafts, vendor_candidates, DocumentIntakeError,
    LocalOpponent,
)

def species(name):
    return {"ピクシー": "clefable", "Clefable": "clefable",
            "キュウコン（アローラ）": "ninetales_alolan",
            "キュウコン(アローラ)": "ninetales_alolan"}.get(name)

def move(name):
    return {"ChArM": "CHARM", "マジカルフレイム": "MYSTICAL_FIRE",
            "Weather Ball": "WEATHER_BALL_ICE"}.get(name)

def legal(mon, value, fast):
    return (mon, value, fast) in {
        ("clefable", "CHARM", True), ("clefable", "MYSTICAL_FIRE", False),
        ("ninetales_alolan", "WEATHER_BALL_ICE", False),
    }

def parse(*pages):
    return roster_drafts(pages, species_lookup=species, move_lookup=move, legal_move=legal)

class IntakeTests(unittest.TestCase):
    def test_multiple_pages_and_same_name_distinct(self):
        groups = parse("相手名：private example hidden\n1. ピクシー | ChArM | マジカルフレイム",
                       "2. キュウコン（アローラ） || Weather Ball\n"
                       "Opponent: private example hidden\n1. Clefable\n"
                       "Own roster:\n2. Clefable")
        self.assertEqual([g.source_pages for g in groups], [(1,2),(2,)])
        self.assertEqual(groups[0].slots[1], ("ninetales_alolan",None,"WEATHER_BALL_ICE",None))
        self.assertIsNone(groups[1].slots[1])
        wire = json.dumps(vendor_candidates(groups, known_species={"clefable","ninetales_alolan"}, legal_move=legal))
        self.assertNotIn("private",wire)
        self.assertNotIn("source_pages",wire)

    def test_separate_explicit_form_never_falls_back_to_base(self):
        groups=parse("相手: Test\n1. キュウコン | アローラ | ? | Weather Ball | ?\n"
                     "2. Clefable | not a form | ChArM | ? | ?\n3. Clefable | 通常 | ChArM | ? | ?")
        g=groups[0]
        self.assertEqual(g.slots[0],("ninetales_alolan",None,"WEATHER_BALL_ICE",None))
        self.assertIsNone(g.slots[1])
        self.assertEqual(g.slots[2],("clefable","CHARM",None,None))

    def test_partial_inputs_do_not_invent_rows_or_moves(self):
        groups=parse("相手: Tester\n1. キュウコン\n2. Clefable | Weather Ball | マジカルフレイム"
                     " | マジカルフレイム\n3. Clefable\n3. Clefable")
        g=groups[0]
        self.assertEqual(g.slots[:4], (None,("clefable",None,"MYSTICAL_FIRE",None),None,None))
        self.assertIn((3,"duplicate_slot"),g.uncertain)
        self.assertIn((1,"unrecognized_species_or_form"),g.uncertain)
        self.assertIn((2,"duplicate_charged_move"),g.uncertain)

    def test_observed_cp_is_kept_by_slot_without_altering_forms_moves_or_vendor(self):
        g,=parse("Opponent: Stock layout\n"
                 "1. CP 1489 Clefable | ChArM | マジカルフレイム\n"
                 "2. キュウコン | アローラ | CP : 1498 | ? | Weather Ball | ?\n"
                 "3. Clefable(CP1499) | ChArM | マジカルフレイム\n"
                 "4. Clefable | ChArM | マジカルフレイム | ? | 1500\n"
                 "5. Clefable | CP:14O9 | ChArM | マジカルフレイム\n"
                 "6. CP 1490 | Clefable | ChArM | マジカルフレイム | CP1491")
        self.assertEqual(g.observed_cps,(1489,1498,1499,1500,None,None))
        self.assertEqual(g.slots[1],("ninetales_alolan",None,"WEATHER_BALL_ICE",None))
        self.assertEqual(g.slots[0],("clefable","CHARM","MYSTICAL_FIRE",None))
        self.assertEqual(g.slots[0],g.slots[3])
        self.assertEqual(g.slots[0],g.slots[4])
        self.assertEqual(g.slots[0],g.slots[5])
        self.assertIn((5,"unrecognized_cp"),g.uncertain)
        self.assertIn((6,"conflicting_cp"),g.uncertain)
        payload=vendor_candidates((g,),known_species={"clefable","ninetales_alolan"},legal_move=legal)
        self.assertEqual(payload["opponents"][0]["slots"][0],["clefable","CHARM","MYSTICAL_FIRE",None])
        self.assertNotIn("1489",json.dumps(payload))

    def test_missing_cp_stays_unknown_and_duplicated_slot_loses_cp(self):
        g,=parse("Opponent: Stock layout\n"
                 "1. Clefable | ChArM\n2. Clefable | CP 1499\n2. Clefable | CP 1498\n"
                 "3. Clefable | CP 100000 | ChArM\n4. Clefable  CP  1488  ChArM")
        self.assertEqual(g.observed_cps,(None,None,None,1488,None,None))
        self.assertIsNone(g.slots[1])
        self.assertIn((3,"unrecognized_cp"),g.uncertain)
        self.assertNotIn((1,"unrecognized_cp"),g.uncertain)

    def test_leading_unlabeled_number_is_not_cp_and_does_not_shift_moves(self):
        group,=parse("Opponent: Stock layout\n"
                     "1. 184 | Clefable | ChArM | マジカルフレイム | ?\n"
                     "2. 184 | Clefable | ChArM | マジカルフレイム | ? | CP 1499\n"
                     "3. Clefable | 通常 | ChArM | マジカルフレイム | ?")
        self.assertEqual(group.slots[:3],(("clefable","CHARM","MYSTICAL_FIRE",None),)*3)
        self.assertEqual(group.observed_cps[:3],(None,1499,None))
        self.assertEqual(group.uncertain,((1,"ambiguous_cp_column"),))

    def test_separate_cp_lines_are_scoped_to_slot_opponent_and_page(self):
        text = (
            "Opponent: Sample A\n"
            "CP: 900\n"
            "1. Clefable | ChArM | マジカルフレイム\n   ＣＰ：１４８８\n\n"
            "2. Clefable | CP1490\n   CP: 1490\n"
            "3. Clefable | CP1491\n   CP: 1492\n"
            "4. Clefable\n   C P: 14O9\n"
            "5. Clefable\nRound footer\nCP: 1495\n"
            "6. Clefable\n"
        )
        second = "CP: 1496\nOpponent: Sample B\nCP: 1497\n1. Clefable\nCP: 1500\n"
        a,b = parse(text, second)
        self.assertEqual(a.observed_cps, (1488,1490,None,None,None,None))
        self.assertEqual(b.observed_cps, (1500,None,None,None,None,None))
        self.assertIn((3,"conflicting_cp"), a.uncertain)
        self.assertIn((4,"unrecognized_cp"), a.uncertain)
        self.assertEqual(a.slots[0], ("clefable","CHARM","MYSTICAL_FIRE",None))

    def test_invalid_candidate_cannot_bypass_using_forged_draft(self):
        opts={"known_species":{"clefable"}, "legal_move":legal}
        for slot in [("clefable","BOGUS_MOVE",None,None),("personal_text",None,None,None)]:
            forged=LocalOpponent("never sent",(slot,None,None,None,None,None),(1,),())
            with self.assertRaises(DocumentIntakeError):
                vendor_candidates((forged,),**opts)

    def test_no_opponent_boundary_does_not_guess(self):
        with self.assertRaisesRegex(DocumentIntakeError,"opponent_layout_unrecognized"):
            parse("自分: A\n1. Clefable")

    def test_pdf_extractor_uses_stdin_and_bounds(self):
        def run(args, **kwargs):
            self.assertEqual(args[0], "pdftotext")
            self.assertEqual(args[-2:], ["-", "-"])
            self.assertEqual(kwargs["input"], b"%PDF-test")
            self.assertNotIn("shell", kwargs)
            return SimpleNamespace(returncode=0, stdout=b"first\fsecond\f")
        self.assertEqual(checked_pages(b"%PDF-test","application/pdf",run=run), ["first","second"])
        with self.assertRaisesRegex(DocumentIntakeError,"document_page_limit"):
            checked_pages(b"%PDF-test","application/pdf",
                          run=lambda *_,**__:SimpleNamespace(returncode=0,stdout=b"x\f"*13))
        with self.assertRaisesRegex(DocumentIntakeError,"needs_image_ocr"):
            checked_pages(b"%PDF-test","application/pdf",
                          run=lambda *_,**__:SimpleNamespace(returncode=0,stdout=b"\f"))

    def test_output_bound_and_overall_deadline(self):
        with self.assertRaisesRegex(DocumentIntakeError,"document_text_limit"):
            checked_pages(b"%PDF-test","application/pdf",
                          run=lambda *_,**__:SimpleNamespace(returncode=0,stdout=b"x"*(128*1024+1)))
        with self.assertRaisesRegex(DocumentIntakeError,"document_time_limit"):
            checked_pages(b"%PDF-test","application/pdf",_deadline=0)

    def test_scanned_page_count_is_not_silently_truncated(self):
        def run(args, **kwargs):
            self.assertEqual(args[0], "pdftotext")
            return SimpleNamespace(returncode=0, stdout=b"\f"*5)
        with self.assertRaisesRegex(DocumentIntakeError, "local_ocr_page_limit"):
            checked_pages(b"%PDF-test", "application/pdf", run=run, scanned_pdf=True)

    def test_images_remove_metadata_before_ocr(self):
        try:
            from PIL import Image, PngImagePlugin
        except ImportError:
            self.skipTest("Pillow unavailable")
        source=io.BytesIO()
        meta=PngImagePlugin.PngInfo(); meta.add_text("author", "private author")
        Image.new("RGB",(30,40)).save(source,format="PNG",pnginfo=meta)
        def run(args, **kwargs):
            self.assertEqual(args[0],"tesseract")
            self.assertNotIn(b"private author",kwargs["input"])
            return SimpleNamespace(returncode=0, stdout=b"Opponent: Placeholder")
        self.assertEqual(checked_pages(source.getvalue(),"image/png",run=run),["Opponent: Placeholder"])

if __name__ == "__main__":
    unittest.main()
