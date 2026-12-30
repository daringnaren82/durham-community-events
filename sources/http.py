"""Shared HTTP client helper.

Why this exists: ``httpx.Client()`` with default settings reads the host's
proxy environment. On some hosts the ``NO_PROXY`` list contains bracketed
IPv6 literals (``[::1]``) that httpx cannot parse as URL patterns, and
client construction itself raises ``InvalidURL: Invalid port: ':1]'``.
So we build clients with ``trust_env=False`` and pass the proxy and CA
bundle explicitly when the environment provides them:

  * ``HTTPS_PROXY``/``https_proxy`` -> proxy (when set, e.g. sandboxed egress)
  * ``SSL_CERT_FILE``              -> TLS verify bundle (custom CA for MITM egress)

On an ordinary host both are unset and the client just goes direct with
default certificate verification.
"""

from __future__ import annotations

import os

import httpx


def http_client(**kwargs) -> httpx.Client:
    verify = os.environ.get("SSL_CERT_FILE") or True
    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or None
    kwargs.setdefault("timeout", 25)
    return httpx.Client(trust_env=False, proxy=proxy, verify=verify, **kwargs)
