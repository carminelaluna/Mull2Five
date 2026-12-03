"""
Rate limiting centralizzato con slowapi.

Si conta per indirizzo, e in negozio l'indirizzo è uno per tutti (il Wi-Fi): chi
deve ancora entrare ha limiti larghi nel minuto, perché una sala piena passi, e
stretti su dieci minuti, perché provare password non renda. Chi è già entrato si
conta per account (key_func=account_or_ip, in security.py).
"""
from slowapi import Limiter

from backend.app.core.config import get_settings
from backend.app.core.visitor import visitor_ip

ACCESS_LIMIT = "60/minute;100/10 minutes"     # accesso, Google
SIGNUP_LIMIT = "30/minute;60/10 minutes"      # account nuovi
EMAIL_LINK_LIMIT = "10/minute;30/10 minutes"  # link spediti per email

# Nei test le richieste partono tutte dallo stesso "indirizzo" e in pochi secondi:
# con il limite acceso una suite lunga si spegne da sola a metà.
limiter = Limiter(
    key_func=visitor_ip,
    # Vale per ogni indirizzo del sito: cento telefoni in sala chiedono tutti gli
    # abbinamenti dello stesso torneo, due volte al minuto.
    default_limits=["600/minute"],
    enabled=get_settings().app_env != "test",
)
