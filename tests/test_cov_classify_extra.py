"""Tests for whoosh.classify similarity and clustering helpers."""

import math

import pytest

from whoosh import classify


def test_shingles_counts_overlapping_ngrams():
    d = dict(classify.shingles("abab", 2))
    assert d == {"ab": 2, "ba": 1}
    assert dict(classify.shingles("abc", 3)) == {"abc": 1}
    assert dict(classify.shingles("ab", 3)) == {}


def test_hamming_distance():
    assert classify.hamming_distance(0b1010, 0b0110) == 2
    assert classify.hamming_distance(5, 5) == 0
    # bits above hashbits are masked
    assert classify.hamming_distance(1 << 40, 0, hashbits=32) == 0
    assert classify.hamming_distance(0xFF, 0, hashbits=4) == 4


def test_simhash_variable_width_is_deterministic_and_similarity_ordered():
    def sh(text):
        return classify.simhash(classify.shingles(text, 3), hashbits=64)

    a = sh("the quick brown fox jumps over the lazy dog")
    assert a == sh("the quick brown fox jumps over the lazy dog")
    near = sh("the quick brown fox jumps over the lazy cat")
    far = sh("completely unrelated sentence about databases and search")
    assert classify.hamming_distance(a, near, 64) < classify.hamming_distance(a, far, 64)
    assert 0 <= a < 2**64


def test_simhash_default_width_uses_builtin_hash():
    out = classify.simhash([("x", 1)], hashbits=32)
    assert 0 <= out < 2**32
    assert out == classify.simhash([("x", 1)], hashbits=32)


def test_simhash_empty_features():
    assert classify.simhash([], hashbits=16) == 0


def test_variance_functions_agree():
    data = [2.0, 4.0, 4.0, 4.0, 5.0, 5.0, 7.0, 9.0]
    expected = 32 / 7
    assert classify.two_pass_variance(data) == pytest.approx(expected)
    pairs = [(x, 1) for x in data]
    assert classify.weighted_incremental_variance(pairs) == pytest.approx(expected)


def test_weighted_variance_weights_matter():
    v_equal = classify.weighted_incremental_variance([(0, 1), (10, 1)])
    v_skew = classify.weighted_incremental_variance([(0, 1), (10, 9)])
    assert v_equal == pytest.approx(50.0)
    assert v_skew == pytest.approx(10.0)


def test_two_pass_variance_single_item_raises():
    with pytest.raises(ZeroDivisionError):
        classify.two_pass_variance([1])


def test_kmeans_separates_two_clusters():
    data = [1.0, 1.1, 0.9, 10.0, 10.2, 9.8]
    labels, centers = classify.kmeans(data, 2, centers=[0.0, 20.0])
    assert labels[:3] == [0, 0, 0]
    assert labels[3:] == [1, 1, 1]
    assert centers[0] == pytest.approx(1.0)
    assert centers[1] == pytest.approx(10.0)


def test_kmeans_random_init_converges():
    data = [0.0, 0.1, 100.0, 100.1]
    labels, centers = classify.kmeans(data, 2)
    assert labels[0] == labels[1] != labels[2] == labels[3]
    assert sorted(round(c) for c in centers) == [0, 100]


def test_swin_sorted_by_span_desc_then_variance():
    data = [1, 2, 3, 50, 90]
    clusters = classify.swin(data, 5)
    assert len(clusters) == len(data)
    keys = [(-span, var) for _, _, span, var in clusters]
    assert keys == sorted(keys)
    # singleton windows (span <= 1) get the 99999 sentinel variance
    assert all(var == 99999 for _, _, span, var in clusters if span <= 1)
    assert clusters[0][2] >= 2


def test_expansion_models_score_monotonic():
    for cls in (classify.Bo1Model, classify.Bo2Model, classify.KLModel):
        m = cls(doc_count=1000, field_length=100000)
        lo = m.score(2, 50, 10)
        hi = m.score(8, 50, 10)
        assert math.isfinite(lo)
        assert math.isfinite(hi)
        assert hi >= lo
        assert math.isfinite(m.normalizer(10.0, 10))


def test_base_expansion_model_is_abstract_and_mean_length():
    m = classify.ExpansionModel(100, 1000)
    assert m.mean_length == 10
    assert classify.ExpansionModel(0, 0).mean_length == 0
    with pytest.raises(NotImplementedError):
        m.normalizer(1.0, 1)
    with pytest.raises(NotImplementedError):
        m.score(1, 1, 1)
