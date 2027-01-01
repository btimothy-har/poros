"""The shapes of secrets that could be in a stored text, and their masking.

The service holds none of the values, so it cannot look for them. The waker takes the sandbox's own
out before it stores a line, and this is behind that: an encoded secret, or one of another shape, is
not found.
"""

import re

_SECRETS = [
    # The program's login, and a key of the model's host.
    (re.compile(rb"sk-ant-[A-Za-z0-9_-]{8,}"), b"[masked]"),
    (re.compile(rb"(Bearer\s+)[A-Za-z0-9._~+/=-]{16,}"), rb"\1[masked]"),
    # A key in a URL's query, as the market data provider takes it.
    (re.compile(rb"((?:api_token|api_key|apikey|access_token)=)[^&\s\"'<\\]+"), rb"\1[masked]"),
    # A password in a URL.
    (re.compile(rb"(://[^/\s:@\"'<>]*:)[^/\s@\"'<>]+@"), rb"\1[masked]@"),
]


def masked(content: bytes) -> bytes:
    for pattern, replacement in _SECRETS:
        content = pattern.sub(replacement, content)
    return content
