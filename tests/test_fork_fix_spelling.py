"""Regression tests: MultiCorrector tuple order and ListCorrector first word."""

from whoosh.spelling import ListCorrector, MultiCorrector


def test_list_corrector_suggests_first_word():
    words = ["apple", "banana", "cherry"]
    assert ListCorrector(words).suggest("aple") == ["apple"]


def test_multi_corrector_merges():
    c1 = ListCorrector(["apple", "banana"])
    c2 = ListCorrector(["apple", "apply"])
    assert set(MultiCorrector([c1, c2], max).suggest("aple")) == {"apple", "apply"}
