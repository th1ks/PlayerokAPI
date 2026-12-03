"""Клиентские методы API."""

from .auth import AuthMethods, OtpResult
from .chat_service import ChatServiceMethods
from .chats import ChatsMethods
from .deals import DealsMethods
from .files import FilesMethods
from .fragment import FragmentMethods
from .games import GamesMethods
from .items import ItemsMethods
from .lottery import LotteryMethods
from .misc import MiscMethods
from .notifications import NotificationsMethods
from .payments import PaymentsMethods
from .session import AuthProfile, AuthServiceMethods, SessionInfo
from .steam import SteamMethods
from .testimonials import TestimonialsMethods
from .tokens import PlTokensMethods
from .transactions import TransactionsMethods
from .viewer import ViewerMethods

__all__ = [
    "AuthMethods",
    "AuthProfile",
    "AuthServiceMethods",
    "ChatServiceMethods",
    "ChatsMethods",
    "DealsMethods",
    "FilesMethods",
    "FragmentMethods",
    "GamesMethods",
    "ItemsMethods",
    "LotteryMethods",
    "MiscMethods",
    "NotificationsMethods",
    "OtpResult",
    "PaymentsMethods",
    "PlTokensMethods",
    "SessionInfo",
    "SteamMethods",
    "TestimonialsMethods",
    "TransactionsMethods",
    "ViewerMethods",
]
