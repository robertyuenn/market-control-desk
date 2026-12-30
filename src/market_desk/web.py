"""One small, safe way to read a web address. Certificates are always verified.

The certifi bundle is used because some Python installers on macOS come without one.
"""

import gzip
import ssl
import urllib.error
import urllib.request

import certifi

from market_desk.errors import DeskError, SourceBlocked


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow a redirect: it could carry the key to another address."""

    def redirect_request(self, *args):
        return None


def http_get(url: str, headers: dict[str, str]) -> bytes:
    """Return the body of one page. A refusal (401, 403, 429) stops the run.

    Messages show the address without its query and never show the headers, which may hold a key.
    """
    shown = url.split("?")[0]
    request = urllib.request.Request(url, headers={**headers, "Accept-Encoding": "gzip"})
    context = ssl.create_default_context(cafile=certifi.where())
    opener = urllib.request.build_opener(
        urllib.request.HTTPSHandler(context=context), _NoRedirect()
    )
    try:
        with opener.open(request, timeout=60) as reply:
            body = reply.read()
            zipped = reply.headers.get("Content-Encoding") == "gzip"
            return gzip.decompress(body) if zipped else body
    except urllib.error.HTTPError as error:
        if error.code in (401, 403, 429):
            raise SourceBlocked(
                f"{shown} refused the request (HTTP {error.code}).", error.code
            ) from None
        raise DeskError(f"{shown} answered HTTP {error.code}.") from None
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise DeskError(f"Could not reach {shown}: {error}.") from None
