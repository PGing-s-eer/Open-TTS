# -*- coding: utf-8 -*-
"""Tests du nettoyeur de texte — rapides, sans modèle ni GPU."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app"))

from textclean import clean_text, split_sentences


def test_code_fence_is_replaced_not_read():
    out = clean_text("Avant\n```python\ndef f():\n    return 1\n```\nAprès")
    assert "def f" not in out
    assert "bloc de code omis" in out


def test_inline_code_keeps_its_content():
    assert "auth" in clean_text("Le module `auth` est corrigé.")


def test_urls_become_a_word():
    out = clean_text("Voir https://example.com/docs pour les détails.")
    assert "http" not in out
    assert "(lien)" in out


def test_markdown_markup_is_stripped():
    out = clean_text("## Titre\n\n- **gras** et _italique_")
    assert "#" not in out and "*" not in out and "_" not in out
    assert "Titre" in out and "gras" in out


def test_file_extensions_are_spelled_out():
    assert "config point yaml" in clean_text("Voir config.yaml.")


def test_paths_are_spelled_out():
    assert "slash" in clean_text("Le endpoint /api/users renvoie 500.")


def test_emojis_are_removed():
    assert "🎉" not in clean_text("Les tests passent 🎉")


def test_terminal_wrapped_lines_are_rejoined():
    # une ligne coupée par le terminal ne doit pas devenir une phrase
    out = clean_text("Le cache Redis était vide quand le\nendpoint a répondu.")
    assert "le endpoint" in out


def test_bullets_become_sentences():
    out = clean_text("- premier point\n- second point")
    assert out.count(".") >= 1
    assert "premier point" in out and "second point" in out


def test_empty_input_stays_empty():
    assert clean_text("") == ""
    assert clean_text("   \n\n  ") == ""


@pytest.mark.parametrize("max_len", [40, 120, 300])
def test_split_sentences_respects_max_len(max_len):
    text = clean_text("Phrase une. Phrase deux ! Phrase trois ? " * 12)
    groups = split_sentences(text, max_len=max_len)
    assert groups
    assert all(len(g) <= max_len for g in groups)


def test_split_sentences_keeps_all_words():
    text = "Alpha bravo. Charlie delta ! Echo foxtrot ?"
    joined = " ".join(split_sentences(text, max_len=20))
    for word in ("Alpha", "bravo", "Charlie", "delta", "Echo", "foxtrot"):
        assert word in joined


def test_split_sentences_cuts_a_sentence_without_punctuation():
    groups = split_sentences("mot " * 200, max_len=50)
    assert all(len(g) <= 50 for g in groups)
