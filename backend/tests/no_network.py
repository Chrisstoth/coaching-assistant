"""Make a test module fail loudly if anything in it reaches the real internet.

The Club Organiser tests use made-up sites. A test that forgot to pass one in would
otherwise talk to the real Club Organiser, so each of those modules calls block() in
setUpModule and unblock() in tearDownModule.
"""
import httpx

_real = httpx.HTTPTransport.handle_request


def _refuse(self, request):
    raise AssertionError(f"A test reached the real network: {request.url}")


def block():
    httpx.HTTPTransport.handle_request = _refuse


def unblock():
    httpx.HTTPTransport.handle_request = _real
