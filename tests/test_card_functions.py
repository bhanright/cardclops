"""The "What the cards do" rows: does:<row> in a search, and the Gallery's counts over a search
(gallery/deckstats.py function_tags and card_does, gallery/query.py, gallery/server.py _functions).

    python -m unittest tests.test_card_functions
"""
import unittest

from gallery import collection, deckstats, server
from gallery.query import QueryError, compile_query
from tests.test_query import make_card, make_entry

TAGS = collection.TagIndex(
    descendants={
        "removal": frozenset({"removal", "removal-burn"}),
        "removal-burn": frozenset({"removal-burn"}),
        "sweeper": frozenset({"sweeper"}),
        "ramp": frozenset({"ramp"}),
        "draw": frozenset({"draw", "cantrip"}),
        "tutor": frozenset({"tutor", "tutor-land-basic", "tutor-creature"}),
    },
    labels={},
)


def build():
    bolt = make_card("Lightning Bolt", type_line="Instant")
    E = {
        "bolt": make_entry(bolt, tags={"removal-burn"}, quantity=4),
        "bolt_again": make_entry(bolt, tags={"removal-burn"}, quantity=2),     # a second printing row
        "wrath": make_entry(make_card("Wrath of God", type_line="Sorcery"), tags={"removal", "sweeper"}),
        "signet": make_entry(make_card("Arcane Signet", type_line="Artifact"), tags={"ramp"}),
        "fetch": make_entry(make_card("Evolving Wilds", type_line="Land"), tags={"ramp", "tutor-land-basic"}),
        "opt": make_entry(make_card("Opt", type_line="Instant"), tags={"cantrip"}),
        "tutor": make_entry(make_card("Worldly Tutor", type_line="Instant"), tags={"tutor-creature"}),
        "cultivate": make_entry(make_card("Cultivate", type_line="Sorcery"), tags={"ramp", "tutor-land-basic"}),
        "bears": make_entry(make_card("Grizzly Bears", type_line="Creature — Bear")),
    }
    return E


class DoesTermTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.E = build()

    def keys(self, text):
        q = compile_query(text, TAGS)
        return {key for key, entry in self.E.items() if q.matches(entry)}

    def test_removal_leaves_sweepers_to_board_wipes(self):
        self.assertEqual(self.keys("does:removal"), {"bolt", "bolt_again"})
        self.assertEqual(self.keys("does:board-wipes"), {"wrath"})

    def test_lands_are_not_ramp_or_tutors(self):
        self.assertEqual(self.keys("does:ramp"), {"signet", "cultivate"})
        self.assertEqual(self.keys("does:tutors"), {"tutor"})       # land searches aren't tutors

    def test_descendant_tags_count(self):
        self.assertEqual(self.keys("does:card-draw"), {"opt"})

    def test_spellings(self):
        for text in ("does:card_draw", "does:draw", "does:Card-Draw", "does=card-draw", 'does:"card draw"'):
            self.assertEqual(self.keys(text), {"opt"}, text)
        self.assertEqual(self.keys("does:wipes"), {"wrath"})

    def test_negation(self):
        everything = set(self.E)
        self.assertEqual(self.keys("-does:removal"), everything - {"bolt", "bolt_again"})
        self.assertEqual(self.keys("does!=removal"), everything - {"bolt", "bolt_again"})

    def test_describes_itself(self):
        self.assertIn("removal", compile_query("does:removal", TAGS).describe())

    def test_unknown_row_says_which_rows_exist(self):
        with self.assertRaises(QueryError) as caught:
            compile_query("does:lifegain", TAGS)
        self.assertIn("does:board-wipes", str(caught.exception))


class GalleryCountTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.E = build()
        cls.counts = server._functions(list(cls.E.values()), TAGS)

    def test_every_row_is_counted(self):
        self.assertEqual(list(self.counts), list(deckstats.FUNCTION_KEYS))

    def test_a_card_counts_once_and_its_copies_add_up(self):
        self.assertEqual(self.counts["removal"], {"cards": 1, "copies": 6})

    def test_counts(self):
        expected = {"ramp": 2, "card_draw": 1, "removal": 1, "board_wipes": 1, "counterspells": 0,
                    "tutors": 1, "protection": 0, "recursion": 0}
        self.assertEqual({key: row["cards"] for key, row in self.counts.items()}, expected)

    def test_each_row_finds_exactly_the_cards_it_counts(self):
        entries = list(self.E.values())
        for key in deckstats.FUNCTION_KEYS:
            q = compile_query(f"does:{key.replace('_', '-')}", TAGS)
            found = {entry.oracle_id for entry in entries if q.matches(entry)}
            self.assertEqual(len(found), self.counts[key]["cards"], key)

    def test_no_tags_no_counts(self):
        self.assertEqual(server._functions([self.E["bears"]], TAGS)["ramp"], {"cards": 0, "copies": 0})


if __name__ == "__main__":
    unittest.main()
