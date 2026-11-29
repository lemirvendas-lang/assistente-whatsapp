import json
import os
import re
import time
import uuid
import requests
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from fastapi import FastAPI, Request, Form, File, UploadFile, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime, Boolean, text
from sqlalchemy.orm import declarative_base, sessionmaker
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv(override=True)

CHAVE_IA = (
    os.getenv("AI_API_KEY")
    or os.getenv("GROQ_API_KEY")
    or os.getenv("OPENAI_API_KEY")
    or ""
).strip()
URL_BASE_IA = (os.getenv("AI_BASE_URL") or "https://api.groq.com/openai/v1").strip()
MODELO_IA = (os.getenv("AI_MODEL") or "openai/gpt-oss-120b").strip()

PHONE_ID_PADRAO_WHATSAPP = "1461961990335423"

_token_env = (os.getenv("WHATSAPP_TOKEN") or "").strip()
_phone_env = (os.getenv("WHATSAPP_PHONE_NUMBER_ID") or "").strip()

valores_exemplo_wa = {
    "",
    "seu-token-aqui",
    "seu_token_aqui",
    "COLE_SEU_TOKEN_AQUI",
    "seu-phone-number-id",
    "seu_phone_number_id",
    "COLE_SEU_PHONE_NUMBER_ID_AQUI",
}

WHATSAPP_TOKEN = "" if (not _token_env or _token_env in valores_exemplo_wa) else _token_env
WHATSAPP_PHONE_NUMBER_ID = (
    PHONE_ID_PADRAO_WHATSAPP
    if (not _phone_env or _phone_env in valores_exemplo_wa or not _phone_env.isdigit())
    else _phone_env
)

WHATSAPP_VERIFY_TOKEN = (
    os.getenv("WHATSAPP_VERIFY_TOKEN") or "meu_token_webhook_secreto_123"
).strip()
WHATSAPP_DESTINO_EQUIPE = (os.getenv("WHATSAPP_DESTINO_EQUIPE") or "").strip()
MERCADOPAGO_ACCESS_TOKEN = (os.getenv("MERCADOPAGO_ACCESS_TOKEN") or "").strip()
APP_BASE_URL = (os.getenv("APP_BASE_URL") or "http://localhost:8000").strip().rstrip("/")

chaves_exemplo = {
    "",
    "AIza-sua-chave-gemini-aqui",
    "sk-sua-chave-openai-aqui",
    "gsk_sua_chave_groq_aqui",
    "COLE_SUA_CHAVE_AQUI",
    "COLE_SUA_CHAVE_GROQ_AQUI",
}

CHAVE_VALIDA = bool(CHAVE_IA and CHAVE_IA not in chaves_exemplo)
cliente_ia = (
    OpenAI(api_key=CHAVE_IA, base_url=URL_BASE_IA, timeout=10.0)
    if CHAVE_VALIDA
    else None
)

HISTORICO_CONVERSAS = defaultdict(list)
NOMES_SESSAO = {}
NOME_INFORMADO_NA_CONVERSA = set()
CONTADOR_RESPOSTAS_SESSAO = defaultdict(int)
MAX_MENSAGENS_HISTORICO = 100
JANELA_CONTEXTO_IA = 20

FUSO_BRASIL = timezone(timedelta(hours=-3))

UPLOAD_DIR = os.path.join("static", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

print(
    f"[STARTUP] IA configurada: {'SIM' if cliente_ia else 'NAO'} | "
    f"URL: {URL_BASE_IA} | Modelo: {MODELO_IA} | Histórico: {MAX_MENSAGENS_HISTORICO} msgs"
)
print(
    f"[STARTUP] WhatsApp Phone ID: {WHATSAPP_PHONE_NUMBER_ID} | "
    f"Token carregado: {'SIM' if WHATSAPP_TOKEN else 'NAO'}"
)

DATABASE_URL = (os.getenv("DATABASE_URL") or "sqlite:///./database.db").strip()
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

if DATABASE_URL.startswith("sqlite"):
    engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
else:
    engine = create_engine(DATABASE_URL)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


class Empresa(Base):
    __tablename__ = "empresas"

    id = Column(Integer, primary_key=True, index=True)
    nome_empresa = Column(String(120), default="Minha Empresa")
    telefone_whatsapp = Column(String(40), default="")
    imagem_url = Column(Text, default="")
    mostrar_imagens_venda = Column(Boolean, default=True)
    catalogo_json = Column(Text, default="[]")
    modo_funil = Column(String(40), default="consultivo")
    objetivo_funil = Column(String(200), default="Agendar visita / passar orçamento / fechar pedido")
    persuasao_perguntas = Column(Boolean, default=True)
    persuasao_prova_social = Column(Boolean, default=True)
    persuasao_cta = Column(Boolean, default=True)
    argumentos_persuasao = Column(Text, default="")
    horarios = Column(Text, default="Segunda a Sexta, das 08h às 18h.")
    produtos_precos = Column(Text, default="Cadastre seus produtos ou serviços e seus preços aqui.")
    faq = Column(Text, default="Perguntas frequentes e políticas da empresa.")
    plano_ativo = Column(String(40), default="nenhum")
    status_assinatura = Column(String(30), default="pendente")
    vencimento_em = Column(DateTime, nullable=True)
    atualizado_em = Column(DateTime, default=datetime.utcnow)


def garantir_colunas_empresa():
    colunas_novas = {
        "imagem_url": "TEXT DEFAULT ''",
        "mostrar_imagens_venda": "BOOLEAN DEFAULT 1",
        "catalogo_json": "TEXT DEFAULT '[]'",
        "modo_funil": "VARCHAR(40) DEFAULT 'consultivo'",
        "objetivo_funil": "VARCHAR(200) DEFAULT 'Agendar visita / passar orçamento / fechar pedido'",
        "persuasao_perguntas": "BOOLEAN DEFAULT 1",
        "persuasao_prova_social": "BOOLEAN DEFAULT 1",
        "persuasao_cta": "BOOLEAN DEFAULT 1",
        "argumentos_persuasao": "TEXT DEFAULT ''",
    }
    try:
        with engine.begin() as conn:
            if DATABASE_URL.startswith("sqlite"):
                info = conn.execute(text("PRAGMA table_info(empresas)")).fetchall()
                existentes = {row[1] for row in info}
                for col, definicao in colunas_novas.items():
                    if col not in existentes:
                        conn.execute(text(f"ALTER TABLE empresas ADD COLUMN {col} {definicao}"))
    except Exception as erro:
        print("[AVISO MIGRACAO]", erro)


Base.metadata.create_all(bind=engine)
garantir_colunas_empresa()

app = FastAPI(title="SaaS Atendimento WhatsApp com IA")
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

PLANOS = {
    "mensal": {"nome": "Plano Mensal", "valor": 49.90, "dias": 30, "descricao": "Assinatura Mensal - IA WhatsApp"},
    "trimestral": {"nome": "Plano Trimestral", "valor": 129.90, "dias": 90, "descricao": "Assinatura Trimestral - IA WhatsApp"},
    "anual": {"nome": "Plano Anual", "valor": 399.90, "dias": 365, "descricao": "Assinatura Anual - IA WhatsApp"},
}


def obter_saudacao_horario() -> str:
    hora = datetime.now(FUSO_BRASIL).hour
    if 5 <= hora < 12:
        return "Bom dia"
    if 12 <= hora < 18:
        return "Boa tarde"
    return "Boa noite"


def aplicar_retardo_digitacao(texto_resposta: str):
    tamanho = len((texto_resposta or "").strip())
    atraso = 1.5 + min(tamanho * 0.025, 3.5)
    print(f"[DIGITACAO] Aguardando {atraso:.1f}s para simular digitação humana...")
    time.sleep(atraso)


def extrair_nome_da_mensagem(mensagem: str) -> str:
    texto = (mensagem or "").strip()
    if not texto:
        return ""

    padroes = [
        r"(?:meu nome [ée]|me chamo|aqui [ée](?: o| a)?|sou(?: o| a)?|pode me chamar de)\s+([A-Za-zÀ-ÿ]{2,25}(?:\s+[A-Za-zÀ-ÿ]{2,25})?)",
    ]
    for padrao in padroes:
        m = re.search(padrao, texto, flags=re.IGNORECASE)
        if m:
            candidato = m.group(1).strip().title()
            palavras_proibidas = {
                "Oi", "Ola", "Olá", "Bom", "Boa", "Dia", "Tarde", "Noite",
                "Tudo", "Bem", "Cliente", "Interessado", "Querendo", "Vendo",
                "Olhando", "Buscando", "Precisando", "Usando"
            }
            primeiro = candidato.split()[0]
            if primeiro not in palavras_proibidas:
                return primeiro

    # Caso a mensagem seja só o próprio nome (ex.: "Carlos" ou "Ana Maria")
    if re.fullmatch(r"[A-Za-zÀ-ÿ]{2,20}(?:\s+[A-Za-zÀ-ÿ]{2,20})?", texto):
        palavras_proibidas = {
            "Oi", "Ola", "Olá", "Bom", "Boa", "Dia", "Tarde", "Noite",
            "Tudo", "Bem", "Sim", "Nao", "Não", "Okay", "Ok", "Valeu", "Obrigado", "Obrigada"
        }
        primeiro = texto.strip().split()[0].title()
        if primeiro not in palavras_proibidas:
            return primeiro

    return ""


def atualizar_nome_sessao(sessao_id: str, mensagem_cliente: str, nome_whatsapp: str = "") -> str:
    nome_msg = extrair_nome_da_mensagem(mensagem_cliente)
    if nome_msg:
        NOMES_SESSAO[sessao_id] = nome_msg
        NOME_INFORMADO_NA_CONVERSA.add(sessao_id)
        return nome_msg

    if nome_whatsapp and nome_whatsapp.strip() and sessao_id not in NOMES_SESSAO:
        primeiro_nome = nome_whatsapp.strip().split()[0].title()
        NOMES_SESSAO[sessao_id] = primeiro_nome

    return NOMES_SESSAO.get(sessao_id, "").strip()


def obter_ou_criar_empresa(db):
    empresa = db.query(Empresa).first()
    if not empresa:
        empresa = Empresa()
        db.add(empresa)
        db.commit()
        db.refresh(empresa)
    return empresa


def carregar_catalogo(empresa: Empresa) -> list:
    try:
        dados = json.loads(empresa.catalogo_json or "[]")
        if isinstance(dados, list) and len(dados) > 0:
            return dados
    except Exception:
        pass
    return [
        {
            "titulo": "",
            "gatilhos": "",
            "preco": "",
            "imagem_url": "",
            "descricao": "",
        }
    ]


def selecionar_item_imagem(empresa: Empresa, mensagem_cliente: str):
    if not getattr(empresa, "mostrar_imagens_venda", True):
        return None

    try:
        itens = json.loads(empresa.catalogo_json or "[]")
    except Exception:
        itens = []

    if not isinstance(itens, list) or not itens:
        return None

    msg = (mensagem_cliente or "").lower().strip()
    if not msg:
        return None

    for item in itens:
        if not isinstance(item, dict):
            continue
        img_url = (item.get("imagem_url") or "").strip()
        if not img_url:
            continue

        termos = []
        gatilhos_raw = (item.get("gatilhos") or "").lower()
        for g in gatilhos_raw.split(","):
            g_limpo = g.strip()
            if len(g_limpo) >= 2:
                termos.append(g_limpo)

        titulo_raw = (item.get("titulo") or "").lower().strip()
        if len(titulo_raw) >= 3:
            termos.append(titulo_raw)
            for palavra in titulo_raw.split():
                if len(palavra) >= 4:
                    termos.append(palavra)

        if any(t in msg for t in termos):
            return item

    return None


def salvar_arquivo_imagem(arquivo: UploadFile) -> str:
    if not arquivo or not arquivo.filename:
        return ""
    ext = os.path.splitext(arquivo.filename)[1].lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp", ".gif"}:
        ext = ".jpg"
    nome_unico = f"{uuid.uuid4().hex}{ext}"
    caminho_completo = os.path.join(UPLOAD_DIR, nome_unico)
    conteudo = arquivo.file.read()
    if not conteudo:
        return ""
    with open(caminho_completo, "wb") as f:
        f.write(conteudo)
    return f"/static/uploads/{nome_unico}"


def assinatura_valida(empresa: Empresa) -> bool:
    if empresa.status_assinatura != "ativo":
        return False
    if empresa.vencimento_em and datetime.utcnow() > empresa.vencimento_em:
        return False
    return True


def registrar_historico(sessao_id: str, papel: str, conteudo: str):
    HISTORICO_CONVERSAS[sessao_id].append({"role": papel, "content": conteudo})
    if len(HISTORICO_CONVERSAS[sessao_id]) > MAX_MENSAGENS_HISTORICO:
        HISTORICO_CONVERSAS[sessao_id] = HISTORICO_CONVERSAS[sessao_id][-MAX_MENSAGENS_HISTORICO:]


def deve_encaminhar_para_equipe(texto: str, tipo_msg: str) -> bool:
    if tipo_msg == "image":
        return True
    t = texto.lower()
    gatilhos = [
        "pedido", "comprar", "fechar", "orçamento", "orcamento",
        "endereço", "endereco", "rua", "avenida", "av.", "bairro",
        "foto", "imagem", "planta", "medida", "total", "frete", "entrega"
    ]
    return any(g in t for g in gatilhos)


def resposta_contingencia(empresa: Empresa, mensagem_cliente: str, nome_conhecido: str = "") -> str:
    saudacao = obter_saudacao_horario()
    msg = mensagem_cliente.lower().strip()
    if not nome_conhecido:
        return f"{saudacao}! Tudo bem? Como posso te chamar?"
    if any(p in msg for p in ["oi", "olá", "ola", "bom dia", "boa tarde", "boa noite"]):
        return f"{saudacao}, {nome_conhecido}! Tudo bem? Como posso te ajudar hoje?"
    return f"{saudacao}! Como posso te ajudar hoje?"


def montar_diretrizes_funil(empresa: Empresa) -> str:
    modo = (getattr(empresa, "modo_funil", None) or "consultivo").strip().lower()
    objetivo = (getattr(empresa, "objetivo_funil", None) or "Agendar visita / passar orçamento / fechar pedido").strip()
    argumentos = (getattr(empresa, "argumentos_persuasao", None) or "").strip()

    if modo == "fechamento":
        estilo_modo = (
            "MODO DO FUNIL: FOCO EM FECHAMENTO.\n"
            "- Seja objetivo, claro e confiante.\n"
            "- Mostre rapidamente como a opção atende ao cliente e convide para dar o próximo passo concreto."
        )
    elif modo == "urgencia":
        estilo_modo = (
            "MODO DO FUNIL: OPORTUNIDADE E URGÊNCIA.\n"
            "- Destaque apenas prazos, condições, vagas ou disponibilidade REAIS que constam nos dados da empresa.\n"
            "- Incentive a decisão sem inventar escassez ou promoção falsa."
        )
    else:
        estilo_modo = (
            "MODO DO FUNIL: CONSULTIVO.\n"
            "- Acolha, entenda o que o cliente precisa e gere confiança antes de empurrar venda.\n"
            "- Guie a conversa em etapas simples até o objetivo."
        )

    tecnicas = []
    if getattr(empresa, "persuasao_perguntas", True):
        tecnicas.append("- Faça no máximo 1 pergunta simples e leve ao final para avançar a conversa.")
    if getattr(empresa, "persuasao_prova_social", True):
        tecnicas.append("- Use benefícios práticos e diferenciais reais da empresa para transmitir segurança.")
    if getattr(empresa, "persuasao_cta", True):
        tecnicas.append(f"- Direcione com naturalidade para o objetivo da empresa: {objetivo}.")

    bloco_tecnicas = "\n".join(tecnicas) if tecnicas else "- Mantenha resposta clara e cordial."
    bloco_argumentos = f"\nDIFERENCIAIS E ARGUMENTOS REAIS:\n{argumentos}" if argumentos else ""

    return f"{estilo_modo}\nOBJETIVO PRINCIPAL: {objetivo}\n{bloco_tecnicas}{bloco_argumentos}".strip()


def gerar_resposta_ia(
    empresa: Empresa,
    mensagem_cliente: str,
    sessao_id: str = "simulador",
    item_imagem=None,
    nome_whatsapp: str = "",
) -> str:
    nome_conhecido = atualizar_nome_sessao(sessao_id, mensagem_cliente, nome_whatsapp=nome_whatsapp)
    acabou_de_informar_nome = bool(extrair_nome_da_mensagem(mensagem_cliente))

    registrar_historico(sessao_id, "user", mensagem_cliente)
    CONTADOR_RESPOSTAS_SESSAO[sessao_id] += 1
    num_resposta = CONTADOR_RESPOSTAS_SESSAO[sessao_id]

    if acabou_de_informar_nome:
        usar_nome_agora = True
    elif nome_conhecido:
        usar_nome_agora = (num_resposta % 3 == 0)
    else:
        usar_nome_agora = False

    saudacao_atual = obter_saudacao_horario()

    if not cliente_ia:
        resp = resposta_contingencia(empresa, mensagem_cliente, nome_conhecido=nome_conhecido)
        registrar_historico(sessao_id, "assistant", resp)
        return resp

    contexto_empresa = f"""
NOME DA EMPRESA: {empresa.nome_empresa}
HORÁRIOS DE ATENDIMENTO: {empresa.horarios}
PRODUTOS, SERVIÇOS E PREÇOS:
{empresa.produtos_precos}

PERGUNTAS FREQUENTES E INFORMAÇÕES ADICIONAIS:
{empresa.faq}
""".strip()

    nota_imagem = ""
    if item_imagem:
        nota_imagem = (
            f"\nIMAGEM SELECIONADA DO CATÁLOGO PARA MOSTRAR AO CLIENTE AGORA: "
            f"{item_imagem.get('titulo', 'Item')} "
            f"{'(' + item_imagem.get('preco') + ')' if item_imagem.get('preco') else ''} - "
            f"{item_imagem.get('descricao', '')}\n"
            "- Mencione com naturalidade que você está enviando/mostrando essa opção e explique o destaque dela."
        )

    diretrizes_funil = montar_diretrizes_funil(empresa)

    if not nome_conhecido:
        regra_nome = (
            "- Você ainda NÃO sabe o nome da pessoa: pergunte educadamente como pode chamá-la "
            "(ex.: 'Como posso te chamar?') de forma leve e natural."
        )
    elif acabou_de_informar_nome:
        regra_nome = (
            f"- A pessoa acabou de informar que o nome dela é '{nome_conhecido}' (mesmo que esteja usando o WhatsApp de outra pessoa, "
            f"passe a tratar essa pessoa por '{nome_conhecido}' daqui em diante). Agradeça educadamente e use '{nome_conhecido}' agora."
        )
    elif usar_nome_agora:
        regra_nome = (
            f"- O nome da pessoa é '{nome_conhecido}'. Use '{nome_conhecido}' de forma leve e natural nesta resposta."
        )
    else:
        regra_nome = (
            f"- O nome da pessoa é '{nome_conhecido}', mas NÃO use o nome dela nesta mensagem "
            "(use o nome apenas às vezes, nunca em toda resposta, para não soar robótico)."
        )

    bloco_nome_e_hora = f"""
SAUDAÇÃO CORRETA AGORA: "{saudacao_atual}"
- Quando cumprimentar ou saudar pelo horário, use "{saudacao_atual}". Se a conversa já começou, não fique repetindo saudação a toda hora.
IDENTIDADE E USO DO NOME:
{regra_nome}
""".strip()

    instrucoes_sistema = f"""
Você é uma atendente humana, simpática e estratégica no WhatsApp da empresa "{empresa.nome_empresa}".
ESTILO DE ATENDIMENTO (MUITO IMPORTANTE):
- Fale como uma pessoa real conversando no WhatsApp: curta, leve, acolhedora e direta.
- Responda APENAS o que o cliente perguntou agora. NÃO despeje blocos longos ou listas enormes sem o cliente pedir.
- Nunca invente preços, taxas, prazos, promoções ou regras que não estejam em DADOS DA EMPRESA ou DIFERENCIAIS E ARGUMENTOS REAIS.
- Se o cliente enviar pedido, endereço, foto ou dúvida que exija conferência humana, avise de forma simples que vai passar para a equipe dar sequência.

{bloco_nome_e_hora}

{diretrizes_funil}
{nota_imagem}

DADOS DA EMPRESA:
{contexto_empresa}
""".strip()

    historico_recente = HISTORICO_CONVERSAS[sessao_id][-JANELA_CONTEXTO_IA:]
    mensagens_envio = [{"role": "system", "content": instrucoes_sistema}] + historico_recente

    modelos_a_tentar = []
    for m in [MODELO_IA, "openai/gpt-oss-20b"]:
        if m and m not in modelos_a_tentar:
            modelos_a_tentar.append(m)

    for modelo in modelos_a_tentar:
        try:
            print(f"[IA] Consultando {modelo} (sessão={sessao_id}, janela={len(historico_recente)})...")
            resposta = cliente_ia.chat.completions.create(
                model=modelo,
                temperature=0.4,
                messages=mensagens_envio,
            )
            texto = (resposta.choices[0].message.content or "").strip()
            if texto:
                registrar_historico(sessao_id, "assistant", texto)
                print(f"[IA] Resposta recebida via {modelo}.")
                return texto
        except Exception as erro:
            print(f"[ERRO IA - {modelo}]", erro)
            continue

    fallback = resposta_contingencia(empresa, mensagem_cliente, nome_conhecido=nome_conhecido)
    registrar_historico(sessao_id, "assistant", fallback)
    return fallback


def enviar_mensagem_whatsapp(para_numero: str, texto: str):
    if not WHATSAPP_TOKEN or not WHATSAPP_PHONE_NUMBER_ID:
        print("[AVISO] Token ou Phone Number ID do WhatsApp não configurado.")
        return

    url = f"https://graph.facebook.com/v25.0/{WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": para_numero,
        "type": "text",
        "text": {"body": texto[:4000]},
    }
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=15)
        print("[WHATSAPP SEND]", resp.status_code, resp.text)
    except Exception as erro:
        print("[ERRO WHATSAPP]", erro)


def enviar_imagem_whatsapp(para_numero: str, imagem_url: str, legenda: str = ""):
    if not WHATSAPP_TOKEN or not WHATSAPP_PHONE_NUMBER_ID:
        return
    url_limpa = (imagem_url or "").strip()
    if not (url_limpa.startswith("http://") or url_limpa.startswith("https://")):
        print("[AVISO IMAGEM WA] Envio direto de imagem pela Meta exige URL pública http/https:", url_limpa)
        return

    url = f"https://graph.facebook.com/v25.0/{WHATSAPP_PHONE_NUMBER_ID}/messages"
    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json",
    }
    img_obj = {"link": url_limpa}
    if legenda:
        img_obj["caption"] = legenda[:1000]

    payload = {
        "messaging_product": "whatsapp",
        "to": para_numero,
        "type": "image",
        "image": img_obj,
    }
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=15)
        print("[WHATSAPP SEND IMG]", resp.status_code, resp.text)
    except Exception as erro:
        print("[ERRO WHATSAPP IMG]", erro)


def encaminhar_para_equipe(remetente_cliente: str, resumo_mensagem: str):
    destino = WHATSAPP_DESTINO_EQUIPE.strip()
    if not destino:
        print("[AVISO] WHATSAPP_DESTINO_EQUIPE não configurado no .env.")
        return
    if destino == str(remetente_cliente):
        return

    texto_encaminhado = (
        f"📩 *Novo encaminhamento do robô*\n"
        f"Cliente: {remetente_cliente}\n"
        f"Conteúdo:\n{resumo_mensagem}"
    )
    enviar_mensagem_whatsapp(destino, texto_encaminhado)


@app.get("/", response_class=HTMLResponse)
def pagina_inicial(request: Request):
    db = SessionLocal()
    try:
        empresa = obter_ou_criar_empresa(db)
        ativa = assinatura_valida(empresa)
        return templates.TemplateResponse(
            "index.html",
            {
                "request": request,
                "empresa": empresa,
                "ativa": ativa,
                "planos": PLANOS,
            },
        )
    finally:
        db.close()


@app.get("/configuracao", response_class=HTMLResponse)
def pagina_configuracao(request: Request, salvo: int = 0):
    db = SessionLocal()
    try:
        empresa = obter_ou_criar_empresa(db)
        return templates.TemplateResponse(
            "configuracao.html",
            {
                "request": request,
                "empresa": empresa,
                "itens_catalogo": carregar_catalogo(empresa),
                "salvo": bool(salvo),
            },
        )
    finally:
        db.close()


@app.post("/configuracao")
async def salvar_configuracao(
    request: Request,
    nome_empresa: str = Form(...),
    telefone_whatsapp: str = Form(""),
    imagem_url: str = Form(""),
    imagem_arquivo: UploadFile = File(None),
    mostrar_imagens_venda: str = Form(""),
    modo_funil: str = Form("consultivo"),
    objetivo_funil: str = Form("Agendar visita / passar orçamento / fechar pedido"),
    persuasao_perguntas: str = Form(""),
    persuasao_prova_social: str = Form(""),
    persuasao_cta: str = Form(""),
    argumentos_persuasao: str = Form(""),
    horarios: str = Form(""),
    produtos_precos: str = Form(""),
    faq: str = Form(""),
):
    db = SessionLocal()
    try:
        empresa = obter_ou_criar_empresa(db)
        empresa.nome_empresa = nome_empresa.strip()
        empresa.telefone_whatsapp = telefone_whatsapp.strip()

        logo_salva = salvar_arquivo_imagem(imagem_arquivo) if imagem_arquivo else ""
        if logo_salva:
            empresa.imagem_url = logo_salva
        else:
            empresa.imagem_url = imagem_url.strip()

        empresa.mostrar_imagens_venda = bool(mostrar_imagens_venda)
        empresa.modo_funil = (modo_funil or "consultivo").strip()
        empresa.objetivo_funil = objetivo_funil.strip()
        empresa.persuasao_perguntas = bool(persuasao_perguntas)
        empresa.persuasao_prova_social = bool(persuasao_prova_social)
        empresa.persuasao_cta = bool(persuasao_cta)
        empresa.argumentos_persuasao = argumentos_persuasao.strip()
        empresa.horarios = horarios.strip()
        empresa.produtos_precos = produtos_precos.strip()
        empresa.faq = faq.strip()

        form = await request.form()
        titulos = form.getlist("item_titulo[]")
        gatilhos_list = form.getlist("item_gatilhos[]")
        precos = form.getlist("item_preco[]")
        urls_list = form.getlist("item_imagem_url[]")
        descricoes = form.getlist("item_descricao[]")
        arquivos_itens = form.getlist("item_imagem_arquivo[]")

        total_itens = max(
            len(titulos), len(gatilhos_list), len(precos), len(urls_list), len(descricoes), len(arquivos_itens), 0
        )
        itens_validos = []
        for i in range(total_itens):
            t = (titulos[i] if i < len(titulos) else "")
            t = t.strip() if isinstance(t, str) else ""
            g = (gatilhos_list[i] if i < len(gatilhos_list) else "")
            g = g.strip() if isinstance(g, str) else ""
            p = (precos[i] if i < len(precos) else "")
            p = p.strip() if isinstance(p, str) else ""
            u = (urls_list[i] if i < len(urls_list) else "")
            u = u.strip() if isinstance(u, str) else ""
            d = (descricoes[i] if i < len(descricoes) else "")
            d = d.strip() if isinstance(d, str) else ""

            arq_item = arquivos_itens[i] if i < len(arquivos_itens) else None
            if hasattr(arq_item, "filename") and arq_item.filename:
                salvo_item = salvar_arquivo_imagem(arq_item)
                if salvo_item:
                    u = salvo_item

            if any([t, g, p, u, d]):
                itens_validos.append({
                    "titulo": t,
                    "gatilhos": g,
                    "preco": p,
                    "imagem_url": u,
                    "descricao": d,
                })

        empresa.catalogo_json = json.dumps(itens_validos, ensure_ascii=False)
        empresa.atualizado_em = datetime.utcnow()
        db.commit()
        return RedirectResponse(url="/configuracao?salvo=1", status_code=303)
    finally:
        db.close()


@app.post("/testar-ia")
def testar_ia(mensagem: str = Form(...), nome_contato: str = Form("")):
    db = SessionLocal()
    try:
        empresa = obter_ou_criar_empresa(db)
        item_img = selecionar_item_imagem(empresa, mensagem)
        resposta = gerar_resposta_ia(
            empresa,
            mensagem,
            sessao_id="simulador",
            item_imagem=item_img,
            nome_whatsapp=nome_contato,
        )
        aplicar_retardo_digitacao(resposta)
        return JSONResponse({
            "resposta": resposta,
            "imagem_url": (item_img or {}).get("imagem_url", ""),
            "imagem_titulo": (item_img or {}).get("titulo", ""),
        })
    finally:
        db.close()


@app.get("/planos", response_class=HTMLResponse)
def pagina_planos(request: Request, ativado: int = 0):
    db = SessionLocal()
    try:
        empresa = obter_ou_criar_empresa(db)
        return templates.TemplateResponse(
            "planos.html",
            {
                "request": request,
                "empresa": empresa,
                "planos": PLANOS,
                "ativa": assinatura_valida(empresa),
                "ativado": bool(ativado),
            },
        )
    finally:
        db.close()


@app.post("/assinar/{plano_id}")
def criar_assinatura(plano_id: str):
    if plano_id not in PLANOS:
        raise HTTPException(status_code=404, detail="Plano não encontrado")

    plano = PLANOS[plano_id]

    if MERCADOPAGO_ACCESS_TOKEN and not MERCADOPAGO_ACCESS_TOKEN.startswith("APP_USR-seu-"):
        url = "https://api.mercadopago.com/checkout/preferences"
        headers = {
            "Authorization": f"Bearer {MERCADOPAGO_ACCESS_TOKEN}",
            "Content-Type": "application/json",
        }
        payload = {
            "items": [
                {
                    "title": plano["descricao"],
                    "quantity": 1,
                    "currency_id": "BRL",
                    "unit_price": plano["valor"],
                }
            ],
            "external_reference": plano_id,
            "back_urls": {
                "success": f"{APP_BASE_URL}/confirmar-plano/{plano_id}",
                "failure": f"{APP_BASE_URL}/planos",
                "pending": f"{APP_BASE_URL}/planos",
            },
            "auto_return": "approved",
        }
        resp = requests.post(url, json=payload, headers=headers, timeout=15)
        if resp.status_code in (200, 201):
            init_point = resp.json().get("init_point")
            if init_point:
                return RedirectResponse(url=init_point, status_code=303)

    return RedirectResponse(url=f"/confirmar-plano/{plano_id}", status_code=303)


@app.get("/confirmar-plano/{plano_id}")
def confirmar_plano(plano_id: str):
    if plano_id not in PLANOS:
        raise HTTPException(status_code=404, detail="Plano não encontrado")

    plano = PLANOS[plano_id]
    db = SessionLocal()
    try:
        empresa = obter_ou_criar_empresa(db)
        empresa.plano_ativo = plano_id
        empresa.status_assinatura = "ativo"
        empresa.vencimento_em = datetime.utcnow() + timedelta(days=plano["dias"])
        empresa.atualizado_em = datetime.utcnow()
        db.commit()
        return RedirectResponse(url="/planos?ativado=1", status_code=303)
    finally:
        db.close()


@app.post("/webhook/mercadopago")
async def webhook_mercadopago(request: Request):
    dados = await request.json()
    print("[WEBHOOK MERCADO PAGO]", dados)
    return JSONResponse({"status": "recebido"})


@app.get("/webhook/whatsapp")
def verificar_webhook_whatsapp(request: Request):
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge")

    if mode == "subscribe" and token == WHATSAPP_VERIFY_TOKEN:
        return HTMLResponse(content=challenge or "", status_code=200)
    raise HTTPException(status_code=403, detail="Token de verificação inválido")


@app.post("/webhook/whatsapp")
async def receber_mensagem_whatsapp(request: Request):
    body = await request.json()
    db = SessionLocal()
    try:
        empresa = obter_ou_criar_empresa(db)

        for entry in body.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})
                contatos = value.get("contacts", [])
                nome_perfil = ""
                if contatos and isinstance(contatos, list):
                    nome_perfil = ((contatos[0].get("profile") or {}).get("name") or "").strip()

                mensagens = value.get("messages", [])

                for msg in mensagens:
                    remetente = msg.get("from")
                    tipo_msg = msg.get("type", "")
                    if not remetente:
                        continue

                    if not assinatura_valida(empresa):
                        enviar_mensagem_whatsapp(
                            remetente,
                            "Este atendimento automático está temporariamente inativo. Por favor, aguarde um atendente humano.",
                        )
                        continue

                    texto_cliente = ""
                    resumo_encaminhamento = ""

                    if tipo_msg == "text":
                        texto_cliente = msg.get("text", {}).get("body", "").strip()
                        resumo_encaminhamento = texto_cliente
                    elif tipo_msg == "image":
                        img_info = msg.get("image", {})
                        legenda = (img_info.get("caption") or "").strip()
                        media_id = img_info.get("id") or ""
                        texto_cliente = (
                            f"[Cliente enviou uma foto{f' com legenda: {legenda}' if legenda else ''}]"
                        )
                        resumo_encaminhamento = (
                            f"Foto recebida (Media ID: {media_id})"
                            + (f"\nLegenda: {legenda}" if legenda else "")
                        )
                    else:
                        texto_cliente = f"[Cliente enviou uma mensagem do tipo {tipo_msg}]"
                        resumo_encaminhamento = texto_cliente

                    if not texto_cliente:
                        continue

                    if deve_encaminhar_para_equipe(texto_cliente, tipo_msg):
                        encaminhar_para_equipe(str(remetente), resumo_encaminhamento)

                    item_img = selecionar_item_imagem(empresa, texto_cliente)
                    resposta_ia = gerar_resposta_ia(
                        empresa,
                        texto_cliente,
                        sessao_id=str(remetente),
                        item_imagem=item_img,
                        nome_whatsapp=nome_perfil,
                    )
                    aplicar_retardo_digitacao(resposta_ia)
                    enviar_mensagem_whatsapp(remetente, resposta_ia)

                    if item_img and item_img.get("imagem_url"):
                        legenda_img = item_img.get("titulo") or ""
                        if item_img.get("preco"):
                            legenda_img = f"{legenda_img} — {item_img.get('preco')}".strip(" —")
                        enviar_imagem_whatsapp(remetente, item_img.get("imagem_url"), legenda=legenda_img)

        return JSONResponse({"status": "ok"})
    finally:
        db.close()


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", "8000"))
    is_local = os.getenv("PORT") is None
    uvicorn.run("app:app", host="0.0.0.0", port=port, reload=is_local)