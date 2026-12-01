"""Interface stubs for the two upstream tickets this service depends on."""

from .gateway import GatewayStub, HttpModelGateway
from .review_queue import ReviewQueueStub
from .taxonomy import SuggestionPoolStub, TaxonomyStub

__all__ = [
    "GatewayStub",
    "HttpModelGateway",
    "ReviewQueueStub",
    "TaxonomyStub",
    "SuggestionPoolStub",
]