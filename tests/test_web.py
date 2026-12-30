"""How a refusal is read. The connection is replaced; nothing goes out."""

import io
import json
import urllib.request
from email.message import Message
from urllib.error import HTTPError

import pytest

from market_desk.errors import SourceBlocked
from market_desk.web import _NoRedirect, http_get


@pytest.mark.parametrize(
    ("body", "said"),
    [
        (json.dumps({"message": "before end of day"}).encode(), "before end of day"),
        (json.dumps({"error": "too many"}).encode(), "too many"),
        (b"<html>no</html>", ""),
        (b"[]", ""),
    ],
)
def test_a_refusal_keeps_the_words_apart_from_what_is_shown(monkeypatch, body, said):
    def refuse(self, request, timeout):
        raise HTTPError(request.full_url, 403, "no", Message(), io.BytesIO(body))

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", refuse)
    with pytest.raises(SourceBlocked) as caught:
        http_get("https://a.example/x?q=private", {"Authorization": "Bearer my-key"})
    assert (caught.value.code, caught.value.said) == (403, said)
    assert "private" not in str(caught.value) and "my-key" not in str(caught.value)


def test_redirects_are_not_followed():
    assert _NoRedirect().redirect_request(None, None, 302, "", {}, "https://b.example") is None
