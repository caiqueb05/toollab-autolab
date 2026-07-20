from app import greet, mean, word_count


def test_greet():
    assert greet("Ada") == "hello, Ada"
    assert greet("") == "hello, world"


def test_word_count():
    assert word_count("one two three") == 3
    assert word_count("") == 0


def test_mean():
    assert mean([1.0, 3.0]) == 2.0
