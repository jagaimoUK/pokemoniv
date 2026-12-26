import unittest
from tools.battle_video_hp_outline import locate
from tools.battle_video_measure import measure_pixels,samplers,validate_profile


W,H=480,1066
BAND=(.31,.24,.94,.49)


def fixture(shift=0, damage=False, second=False):
    img=bytearray(bytes((80,105,150))*W*H)
    def box(x0,y0,x1,y1):
        for y in range(y0,y1+1):
            for x in range(x0,x1+1):
                if x in (x0,x1) or y in (y0,y1):
                    rgb=(244,245,253)
                elif x-x0 < 83:
                    rgb=(24,246,190)
                elif damage and x-x0 < 100:
                    rgb=(235,100,20)
                else:
                    rgb=(38,56,68)
                p=3*(y*W+x)
                img[p:p+3]=bytes(rgb)
    box(258+shift,390,396+shift,403)
    if second:
        box(182,300,320,313)
    return img


def profile(active=True, overlap=False):
    field={"kind":"bar","roi":[.5,.35,.8,.39],"fill":[[24,246,190]],"empty":[[38,56,68]],
           "opponent_outline":list(BAND)}
    if active:
        field["active_ranges_ms"]=[[5,40]]
    selfhp={**field,"roi":[.35,.28,.6,.31]} if overlap else {"kind":"bar","unavailable":"not_visible"}
    selfhp.pop("opponent_outline",None)
    return {"fields":{"self_hp":selfhp,"opponent_hp":field,
                      "self_charge_1":{"kind":"arc","unavailable":"not_visible"},
                      "self_charge_2":{"kind":"arc","unavailable":"not_visible"}}}


class HpOutlineTests(unittest.TestCase):
    def test_verified_outline_tracks_horizontal_position_and_limits_fill(self):
        for displacement in (-24,0,24):
            result,reason,coords=locate(fixture(shift=displacement),W,H,BAND)
            self.assertEqual(reason,"measured")
            self.assertAlmostEqual(result,.60,delta=.03)
            self.assertLessEqual(abs(coords[0]-(258+displacement)),3)

    def test_damage_color_and_second_outline_abstain(self):
        self.assertEqual(locate(fixture(damage=True),W,H,BAND)[:2],(None,"damage_animation_color"))
        self.assertEqual(locate(fixture(second=True),W,H,BAND)[:2],(None,"multiple_outline_candidates"))

    def test_profile_forces_phase_and_nonoverlapping_actor_role(self):
        with self.assertRaisesRegex(ValueError,"reviewed active ranges"):
            validate_profile(profile(active=False))
        with self.assertRaisesRegex(ValueError,"overlaps player HP"):
            validate_profile(profile(overlap=True))
        samples=samplers(validate_profile(profile())[0],W,H)
        self.assertIsNone(measure_pixels(fixture(),samples,40)[0]["opponent_hp"])
        result=measure_pixels(fixture(),samples,10)
        self.assertAlmostEqual(result[0]["opponent_hp"],.60,delta=.03)
