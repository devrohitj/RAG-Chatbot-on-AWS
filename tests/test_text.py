"""Unit tests for the text cleaning and chunking helpers in ingest.py."""
import ingest


def test_clean_expands_ligatures():
    assert ingest.clean("veri\ufb01es con\ufb01gurations") == "verifies configurations"


def test_clean_removes_control_and_soft_hyphen_characters():
    assert ingest.clean("a\x00b\u00adc") == "abc"


def test_clean_collapses_spaces_and_blank_lines():
    assert ingest.clean("a   b\t\tc\n\n\n\nd") == "a b c\n\nd"


def test_clean_keeps_real_hyphenated_terms():
    assert "cross-Region" in ingest.clean("cross-Region failover")


def test_clean_strips_outer_whitespace():
    assert ingest.clean("  hello \n") == "hello"


def test_chunk_empty_text_yields_nothing():
    assert list(ingest.chunk("", size=10, overlap=2)) == []


def test_chunk_short_text_is_one_chunk():
    assert list(ingest.chunk("hello", size=10, overlap=2)) == ["hello"]


def test_chunk_size_is_never_exceeded():
    text = "x" * 95
    assert all(len(c) <= 20 for c in ingest.chunk(text, size=20, overlap=5))


def test_chunk_overlap_is_applied():
    text = "".join(chr(97 + i % 26) for i in range(60))
    chunks = list(ingest.chunk(text, size=20, overlap=5))
    assert chunks[0][-5:] == chunks[1][:5]


def test_chunks_cover_the_whole_text():
    text = "".join(chr(97 + i % 26) for i in range(103))
    chunks = list(ingest.chunk(text, size=20, overlap=5))
    rebuilt = chunks[0]
    for c in chunks[1:]:
        rebuilt += c[5:]
    assert rebuilt == text


def test_chunk_does_not_loop_forever_when_overlap_is_too_large():
    chunks = list(ingest.chunk("abcdefghij", size=4, overlap=10))
    assert len(chunks) == 10  # advances one character at a time
