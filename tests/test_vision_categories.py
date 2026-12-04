"""Regression: broad semantic categories must not be inferred from substrings
inside unrelated proper names or ordinary words.
"""
import unittest
from src.vision_semantics import scene_categories


class SceneCategoriesTest(unittest.TestCase):
    def test_bonaventura_is_not_an_airship(self):
        text = (
            "A Paramount prepara um filme de Cyberpunk 2077. "
            "Lorenzo di Bonaventura está envolvido na produção."
        )
        self.assertNotIn("airship", scene_categories(text))

    def test_a_real_spaceship_keeps_its_category(self):
        self.assertIn("airship", scene_categories("Uma nave sobrevoa a cidade."))
        self.assertIn("airship", scene_categories("Uma nave espacial cruza o céu."))

    def test_non_descriptive_words_are_not_subject_identifiers(self):
        self.assertNotIn("settlement", scene_categories("A velocidade melhora no jogo."))
        self.assertNotIn("interface", scene_categories("O tempo passado no jogo."))

    def test_monster_hunting_is_not_mislabeled_as_demon_or_platformer(self):
        text = "Monster Hunter Wilds chega a uma nova plataforma, com caçadas e monstros gigantes nas Terras Proibidas."
        categories = scene_categories(text)
        self.assertIn("monster_hunt", categories)
        self.assertNotIn("demon", categories)
        self.assertNotIn("platformer", categories)

    def test_real_subject_categories_still_match(self):
        self.assertIn("settlement", scene_categories("A cidade de Night City."))
        self.assertIn("combat", scene_categories("O combate e os inimigos."))
        self.assertIn("interface", scene_categories("Árvore de habilidades e inventário."))

    def test_coop_and_pvp_shooter_modes_map_to_combat_not_puzzle(self):
        text = "Guns of Eschaton pode ser jogado sozinho ou em cooperativo, com progressão para dois jogadores, e também oferece PvP."
        categories = scene_categories(text)
        self.assertIn("combat", categories)
        self.assertNotIn("cooperative_puzzle", categories)

    def test_cooperative_puzzle_keeps_its_specific_category(self):
        categories = scene_categories("Dois jogadores precisam cooperar para resolver enigmas e puzzles.")
        self.assertIn("cooperative_puzzle", categories)


if __name__ == "__main__":
    unittest.main()
