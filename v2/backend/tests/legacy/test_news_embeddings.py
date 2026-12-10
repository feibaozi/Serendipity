from unittest.mock import Mock

import numpy as np
import pytest

from app.news_policy.embeddings import NewsEmbedder, QUERY_PROMPT


def fake_embedder():
    embedder = NewsEmbedder()
    model = Mock()
    model.max_seq_length = 4096
    model.tokenizer.return_value = {"input_ids": [1, 2]}
    model.encode.return_value = np.array([[1.0, 0.0]])
    embedder._model = model
    return embedder, model


def test_query_instruction_and_document_role():
    embedder, model = fake_embedder()
    assert embedder.encode(["news"], query=True).dtype == np.float32
    assert model.encode.call_args.kwargs["prompt"] == QUERY_PROMPT
    embedder.encode(["object"])
    assert model.encode.call_args.kwargs["prompt"] == ""
    assert model.encode.call_args.kwargs["normalize_embeddings"] is True


@pytest.mark.parametrize("texts", [[], [""], [" "], [None]])
def test_invalid_input_does_not_load_model(texts):
    embedder = NewsEmbedder()
    with pytest.raises(ValueError):
        embedder.encode(texts)
    assert embedder._model is None


def test_long_input_is_not_silently_truncated():
    embedder, model = fake_embedder()
    model.tokenizer.return_value = {"input_ids": [1] * 4097}
    with pytest.raises(ValueError, match="split"):
        embedder.encode(["long"])
    model.encode.assert_not_called()


def test_nonfinite_output_rejected():
    embedder, model = fake_embedder()
    model.encode.return_value = np.array([[np.nan]])
    with pytest.raises(RuntimeError):
        embedder.encode(["news"])


def test_missing_local_model_does_not_download(tmp_path):
    with pytest.raises(FileNotFoundError, match="Local embedding model missing"):
        NewsEmbedder(tmp_path).encode(["news"])


def test_wrong_output_row_count_rejected():
    embedder, model = fake_embedder()
    model.encode.return_value = np.zeros((2, 3))
    with pytest.raises(RuntimeError):
        embedder.encode(["news"])


def test_zero_vector_rejected():
    embedder, model = fake_embedder()
    model.encode.return_value = np.zeros((1, 3))
    with pytest.raises(RuntimeError, match="unit norm"):
        embedder.encode(["news"])
