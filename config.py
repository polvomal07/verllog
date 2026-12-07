"""
Configuração central do sistema Verllog Logística.

Tudo que você pode querer ajustar sem mexer na lógica do sistema mora aqui:
identidade da marca, regras do código de rastreio, fluxo de status e o
intervalo de dias entre cada etapa da entrega.
"""

import os
from datetime import date
from pathlib import Path

# Pasta raiz do projeto (onde este arquivo está).
BASE_DIR = Path(__file__).resolve().parent


def _url_do_banco():
    """
    Escolhe o banco de dados.

    Sem a variável DATABASE_URL definida (seu PC), usa SQLite num arquivo
    local. Com ela definida (servidor), usa PostgreSQL, que guarda os dados
    fora da máquina do site e por isso sobrevive a reinícios e atualizações.

    Serviços de hospedagem entregam a URL começando com 'postgres://', que é
    um formato antigo que o SQLAlchemy não aceita mais. A troca abaixo ajusta
    isso e aponta para o driver psycopg 3.
    """
    url = os.environ.get("DATABASE_URL", "").strip()

    if not url:
        return f"sqlite:///{BASE_DIR / 'database.db'}"

    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql+psycopg://", 1)
    elif url.startswith("postgresql://"):
        url = url.replace("postgresql://", "postgresql+psycopg://", 1)

    return url


class Config:
    # ------------------------------------------------------------------
    # Flask
    # ------------------------------------------------------------------
    SECRET_KEY = os.environ.get("SECRET_KEY", "verllog-chave-de-desenvolvimento")

    # Cookie de login: só por HTTPS no servidor (no PC é http), nunca lido
    # por JavaScript e não enviado em formulários vindos de outros sites.
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = bool(os.environ.get("DATABASE_URL"))
    # Login no painel vale por 12 horas; depois pede a senha de novo.
    PERMANENT_SESSION_LIFETIME = 12 * 60 * 60

    # ------------------------------------------------------------------
    # Banco de dados
    # ------------------------------------------------------------------
    SQLALCHEMY_DATABASE_URI = _url_do_banco()
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Conexões de banco gratuito costumam cair depois de alguns minutos
    # ociosas. Isso testa a conexão antes de usar e reconecta sozinho, em vez
    # de devolver erro para quem estava consultando um código.
    SQLALCHEMY_ENGINE_OPTIONS = {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }

    # ------------------------------------------------------------------
    # Upload de planilhas (usado a partir da Fase 3)
    # ------------------------------------------------------------------
    UPLOAD_FOLDER = BASE_DIR / "uploads"
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10 MB
    EXTENSOES_PERMITIDAS = {".xlsx", ".xls", ".csv"}

    # Colunas obrigatórias da planilha de clientes.
    COLUNAS_PLANILHA = [
        "codigo_rastreio",
        "nome",
        "cpf",
        "endereco",
        "numero",
        "bairro",
        "cidade",
        "estado",
        "cep",
        "data_cadastro",
    ]

    # ------------------------------------------------------------------
    # Identidade da transportadora fictícia
    # ------------------------------------------------------------------
    EMPRESA_NOME = "Verllog Logística"
    EMPRESA_SLOGAN = "Sua entrega no caminho certo."
    EMPRESA_CNPJ = "00.000.000/0001-00"
    EMPRESA_EMAIL = "help@verllog.com"
    EMPRESA_TELEFONE = "(92) 3199-5637"
    # Mesmo número no formato internacional, usado no link "Ligar agora".
    EMPRESA_TELEFONE_LINK = "+559231995637"

    # ------------------------------------------------------------------
    # Código de rastreamento: BR + 12 dígitos + 1 letra maiúscula
    # Ex.: BR263198595496D  (15 caracteres)
    # ------------------------------------------------------------------
    # Como a Verllog é operadora terceirizada, o prefixo de duas letras
    # identifica quem originou a postagem — cada loja parceira tem o seu. Por
    # isso a validação aceita qualquer par de letras, e não um prefixo fixo.
    CODIGO_PREFIXO = "VL"  # usado só quando o sistema precisa GERAR um código
    CODIGO_QTD_DIGITOS = 12
    CODIGO_REGEX = r"^[A-Z]{2}\d{12}[A-Z]$"
    CODIGO_TAMANHO = 15

    # A planilha de operação já em uso traz códigos antigos que não seguem o
    # padrão acima (alguns terminam em número, outros usam outro prefixo).
    # Com ACEITAR_CODIGOS_LEGADOS ligado, esses códigos são importados como
    # estão, para não perder o histórico — mas todo código NOVO que o sistema
    # gerar continua saindo no padrão oficial.
    ACEITAR_CODIGOS_LEGADOS = True
    # O lookahead segura o legado no mesmo teto de 15 caracteres da coluna.
    CODIGO_REGEX_LEGADO = r"^(?=.{10,15}$)[A-Z]{2}\d{8,13}[A-Z]?$"

    # ------------------------------------------------------------------
    # Motor de rastreamento (Fase 7)
    #
    # O status avança sozinho conforme a diferença entre a data de hoje e a
    # data_cadastro do pedido. Nada precisa rodar em segundo plano.
    #
    # Em vez de um intervalo fixo entre etapas, cada status tem o seu DIA no
    # cronograma, contado a partir do cadastro. Isso permite ritmo desigual:
    # o início anda rápido, a transferência demora, e as duas tentativas de
    # entrega caem em dias exatos. O trajeto inteiro fecha em 35 dias.
    # ------------------------------------------------------------------
    DURACAO_TOTAL_DIAS = 35

    CRONOGRAMA = {
        "Pedido postado": 0,
        "Pedido processado": 3,
        "Objeto coletado": 6,
        # As etapas "Em transferência" ficam na janela definida abaixo.
        "Centro de distribuição": 20,
        "Unidade de destino": 24,
        "Tentativa de entrega não realizada": 28,
        "Nova tentativa de entrega": 30,
        "Saiu para entrega": 33,
        "Entregue": 35,
    }

    # Janela em que as etapas "Em transferência" são distribuídas. Quantos
    # eventos entram aí depende de quantos centros a rota atravessa, mas o
    # trajeto todo continua terminando em DURACAO_TOTAL_DIAS.
    JANELA_TRANSFERENCIA = (6, 20)

    # ------------------------------------------------------------------
    # Cronograma de 45 dias (out/2026)
    #
    # Vale para todo pedido NOVO. Os pedidos que já estavam no banco seguem
    # no cronograma de 35 dias acima, para ninguém mudar de etapa de repente.
    #
    # Dias 0 a 9: uma atualização por dia. Do dia 11 ao 45: uma a cada 2
    # dias. Entre estados o objeto fica pelo menos 2 dias em trânsito.
    # As 9 últimas etapas (unidade de destino até a entrega) são fixas nos
    # dias 29 a 45; o que vem antes se ajusta ao tamanho da rota.
    # ------------------------------------------------------------------
    DURACAO_TOTAL_DIAS_45 = 45
    DIAS_ATUALIZACAO_45 = list(range(0, 10)) + list(range(11, 46, 2))
    DIAS_EM_TRANSITO = 2

    # Pedidos com a rota adiantada (pedido explícito, só para estes
    # códigos): na data indicada o pedido já está na etapa de número
    # indicado. O começo segue o ritmo normal enquanto dá; as etapas que não
    # cabem são encurtadas até essa data, e depois dela o fluxo continua de
    # 2 em 2 dias.
    # O repositório é público, então os códigos ficam guardados como SHA-256
    # (sha256 do código em maiúsculas); services/rastreamento.py compara
    # pelo hash. Assim ninguém tira daqui um código real para consultar.
    ROTAS_ADIANTADAS = {
        "b26905d3d7b4aaea3216317f4fd7f38a6c5ba748911226fe1a08d204b3f9f4fe": (date(2026, 11, 13), 23),
        "beb227bcb715f1612ecdc4bcd198701543437ef59cf934ddcbd3bb7f3bba04e4": (date(2026, 11, 13), 16),
        "81980d16b8f804d9eda18abf4b20c5f87201dc6fc091f47ee3451378cc4fbbff": (date(2026, 11, 13), 15),
    }

    # Pedido importado de noite ou de madrugada (horário de Brasília) tem a
    # primeira atualização às 18:00. De madrugada, vale o dia anterior.
    # Brasília não tem horário de verão desde 2019: UTC-3 fixo.
    FUSO_BRASILIA_UTC = -3
    HORA_INICIO_NOITE = 18
    HORA_FIM_MADRUGADA = 6
    HORA_COLETA_NOITE = 18

    # Fluxo de status, na ordem (usado só para listar contagens no terminal).
    FLUXO_STATUS = [
        "Pedido postado",
        "Pedido processado",
        "Objeto coletado",
        "Objeto recebido na unidade de origem",
        "Objeto em triagem",
        "Objeto em processamento",
        "Objeto em conferência",
        "Objeto em separação",
        "Consolidação de carga",
        "Aguardando transferência",
        "Objeto liberado para transporte",
        "Em transferência",
        "Em trânsito",
        "Objeto recebido no centro de distribuição",
        "Centro de distribuição",
        "Unidade de destino",
        "Aguardando roteirização",
        "Saiu para entrega",
        "Tentativa de entrega não realizada",
        "Aguardando nova tentativa",
        "Nova tentativa de entrega",
        "Entregue",
    ]
    STATUS_FINAL = "Entregue"

    # ------------------------------------------------------------------
    # Painel administrativo (login simples, apenas para demonstração)
    # ------------------------------------------------------------------
    ADMIN_USUARIO = os.environ.get("ADMIN_USUARIO", "admin")
    ADMIN_SENHA = os.environ.get("ADMIN_SENHA", "verllog2026")


class TestConfig(Config):
    """Configuração usada pelos testes automatizados (Fase 11)."""

    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
