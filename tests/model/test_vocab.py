from heartline.model.vocab import Category, EntityType

# The strings in architecture.md section 2, copied by hand so a typo in vocab.py is caught.
CATEGORY_STRINGS = [
    "coding",
    "advising",
    "ai coding",
    "browsing",
    "building",
    "code reviewing",
    "communicating",
    "debugging",
    "designing",
    "indexing",
    "learning",
    "manual testing",
    "meeting",
    "notes",
    "planning",
    "researching",
    "running tests",
    "supporting",
    "translating",
    "writing docs",
    "writing tests",
]
ENTITY_TYPE_STRINGS = ["file", "domain", "url", "event", "app"]


def test_categories_are_the_documented_strings():
    assert [category.value for category in Category] == CATEGORY_STRINGS


def test_entity_types_are_the_documented_strings():
    assert [entity_type.value for entity_type in EntityType] == ENTITY_TYPE_STRINGS


def test_members_compare_equal_to_plain_strings():
    assert Category.AI_CODING == "ai coding"
    assert EntityType.APP == "app"
    assert "coding" in set(Category)
