"""
Proteções do site: token CSRF, limite de tentativas, cabeçalhos de segurança
e validação do destino depois do login.

Fica num arquivo próprio para o app.py só precisar chamar
`registrar_seguranca(app)`.
"""

import hmac
import secrets
import threading
import time
from collections import defaultdict, deque

from flask import abort, request, session


# ----------------------------------------------------------------------
# CSRF
# ----------------------------------------------------------------------


def token_csrf():
    """Token guardado na sessão e repetido em todo formulário POST."""
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def _verificar_csrf():
    if request.method != "POST":
        return
    enviado = request.form.get("csrf_token", "")
    esperado = session.get("csrf", "")
    if not esperado or not hmac.compare_digest(enviado, esperado):
        abort(400)


# ----------------------------------------------------------------------
# Limite de tentativas (memória de cada processo do gunicorn)
# ----------------------------------------------------------------------


class Limitador:
    """Conta eventos por IP numa janela de tempo deslizante."""

    def __init__(self, maximo, janela_segundos):
        self.maximo = maximo
        self.janela = janela_segundos
        self._eventos = defaultdict(deque)
        self._trava = threading.Lock()

    def _limpar(self, fila, agora):
        while fila and agora - fila[0] > self.janela:
            fila.popleft()

    def bloqueado(self, chave):
        with self._trava:
            fila = self._eventos[chave]
            self._limpar(fila, time.monotonic())
            return len(fila) >= self.maximo

    def registrar(self, chave):
        with self._trava:
            agora = time.monotonic()
            fila = self._eventos[chave]
            self._limpar(fila, agora)
            fila.append(agora)
            # Não deixa o dicionário crescer sem fim com IPs antigos.
            if len(self._eventos) > 10000:
                for velha in [k for k, f in self._eventos.items() if not f]:
                    del self._eventos[velha]

    def zerar(self, chave):
        with self._trava:
            self._eventos.pop(chave, None)


# Login: 5 senhas erradas em 15 minutos bloqueiam o IP por 15 minutos.
limite_login = Limitador(maximo=5, janela_segundos=15 * 60)

# Rastreio: 30 códigos inexistentes em 10 minutos bloqueiam o IP. Quem
# digita o próprio código certo nunca chega perto disso.
limite_rastreio = Limitador(maximo=30, janela_segundos=10 * 60)


def ip_do_visitante():
    """
    IP real de quem acessa. O Render fica atrás da Cloudflare, então o
    remote_addr é um IP da Cloudflare, compartilhado por muita gente. O IP
    do visitante vem no CF-Connecting-IP, que a Cloudflare sempre
    sobrescreve (quem acessa não consegue forjar). No PC, sem Cloudflare,
    vale o remote_addr.
    """
    return (
        request.headers.get("CF-Connecting-IP")
        or request.remote_addr
        or "desconhecido"
    )


def senha_confere(digitada, correta):
    """Comparação em tempo constante, para não vazar a senha pelo relógio."""
    return hmac.compare_digest(digitada.encode(), correta.encode())


# ----------------------------------------------------------------------
# Destino depois do login
# ----------------------------------------------------------------------


def destino_seguro(destino):
    """Só aceita caminhos do próprio site, como /admin/pedido/BR..."""
    if not destino or not destino.startswith("/"):
        return None
    if destino.startswith("//") or "\\" in destino:
        return None
    return destino


# ----------------------------------------------------------------------
# Cabeçalhos
# ----------------------------------------------------------------------


def _cabecalhos(resposta):
    resposta.headers.setdefault(
        "Strict-Transport-Security", "max-age=31536000; includeSubDomains"
    )
    resposta.headers.setdefault("X-Frame-Options", "DENY")
    resposta.headers.setdefault("X-Content-Type-Options", "nosniff")
    resposta.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.path.startswith("/admin"):
        # Página do painel nunca fica guardada em cache de navegador/proxy.
        resposta.headers["Cache-Control"] = "no-store"
    return resposta


def registrar_seguranca(app):
    app.before_request(_verificar_csrf)
    app.after_request(_cabecalhos)
    app.jinja_env.globals["csrf_token"] = token_csrf
