import json
import tempfile
import unittest
from pathlib import Path

from pvpoke_direct_backend import DirectMatrixClient


ROOT = Path(__file__).resolve().parents[1]


class MegaChargedMoveLookaheadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = json.loads(
            (ROOT / 'tests/fixtures/mega_charged_move_lookahead.json').read_text(encoding='utf-8')
        )
        cls.rows = {row['species']: row for row in fixture['rows']}
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        work = Path(tmp.name)
        gamemaster = work / 'gamemaster.json'
        gamemaster.write_text(json.dumps(fixture['gamemaster']), encoding='utf-8')
        cls.client = DirectMatrixClient(gamemaster=gamemaster, log_dir=work, source=ROOT / 'vendor/pvpoke')
        cls.addClassCleanup(cls.client.close)

    def assert_matchup(self, self_id, opponent_id, shields, rating, charged_moves, *, actor=0):
        own, opponent = self.rows[self_id], self.rows[opponent_id]
        detail = self.client.strategy('detail', {'self': own, 'opponent': opponent, 'shields': shields})
        self.assertEqual(detail['rating'], rating)
        self.assertEqual(self.client.simulate([own], [opponent], shields)[1][1], rating)
        self.assertEqual(
            [(event['turn'], event['move_id'], event['damage'], event['shielded'])
             for event in detail['events'] if event['actor'] == actor and event['kind'] == 'charged'],
            charged_moves,
        )
        return detail

    def test_clefable_throws_twice_before_fainting_even_from_the_other_side(self):
        moves = [(15, 'METEOR_MASH', 62, False), (24, 'METEOR_MASH', 62, False)]
        detail = self.assert_matchup('clefable_mega', 'azumarill', (0, 0), 392, moves)
        self.assertEqual(detail['outcome'], 'opponent_ko_win')
        self.assert_matchup('azumarill', 'clefable_mega', (0, 0), 607, moves, actor=1)

    def test_clefable_still_uses_its_matchup_appropriate_move(self):
        self.assert_matchup('clefable_mega', 'wigglytuff', (0, 0), 495, [(15, 'METEOR_MASH', 176, False)])
        self.assert_matchup(
            'clefable_mega', 'giratina_altered', (0, 0), 619, [(13, 'MOONBLAST_PLUS', 129, False)],
        )

    def test_another_mega_can_prefer_its_extra_move_for_a_second_cast(self):
        self.assert_matchup(
            'skarmory_mega', 'clodsire', (0, 0), 497,
            [(20, 'DRILL_PECK_PLUS', 70, False), (28, 'DRILL_PECK_PLUS', 70, False)],
        )

    def test_a_second_cast_can_change_the_outcome_with_shields(self):
        detail = self.assert_matchup(
            'raichu_mega_y', 'wigglytuff', (1, 1), 523,
            [(17, 'VOLT_TACKLE', 1, True), (21, 'VOLT_TACKLE', 105, False)],
        )
        self.assertEqual(detail['outcome'], 'self_ko_win')

    def test_hidden_opponent_moves_keep_the_existing_detail_policy(self):
        detail = self.client.strategy('detail', {
            'self': self.rows['clefable_mega'], 'opponent': self.rows['azumarill'],
            'shields': [0, 0], 'public_moves': False,
        })
        self.assertEqual(detail['rating'], 272)
        self.assertEqual(
            [event['move_id'] for event in detail['events'] if event['actor'] == 0 and event['kind'] == 'charged'],
            ['MOONBLAST_PLUS'],
        )
