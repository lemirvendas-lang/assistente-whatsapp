from typing import Dict, Any
from fastapi import Request

SUPPORTED_LANGS = ("pt", "en", "es")
DEFAULT_LANG = "pt"


def normalize_lang(value: str | None) -> str:
    if not value:
        return ""
    cleaned = value.strip().lower().replace("_", "-")
    primary = cleaned.split(",")[0].split(";")[0].strip()
    if primary.startswith("pt"):
        return "pt"
    if primary.startswith("en"):
        return "en"
    if primary.startswith("es"):
        return "es"
    for part in cleaned.replace(",", " ").replace(";", " ").split():
        base = part.split("-")[0].strip()
        if base in SUPPORTED_LANGS:
            return base
    return ""


def detect_from_accept_language(accept_language: str | None) -> str:
    if not accept_language:
        return DEFAULT_LANG
    for token in accept_language.split(","):
        code = token.split(";")[0].strip().lower()
        if code.startswith("pt"):
            return "pt"
        if code.startswith("en"):
            return "en"
        if code.startswith("es"):
            return "es"
    return DEFAULT_LANG


def resolve_lang(request: Request) -> tuple[str, bool]:
    """
    Retorna (idioma_ativo, deve_setar_cookie).
    Prioridade:
      1. Query param ?lang=pt|en|es
      2. Cookie 'lang'
      3. Cabeçalho HTTP 'Accept-Language'
    """
    query_lang = normalize_lang(request.query_params.get("lang"))
    if query_lang in SUPPORTED_LANGS:
        return query_lang, True

    cookie_lang = normalize_lang(request.cookies.get("lang"))
    if cookie_lang in SUPPORTED_LANGS:
        return cookie_lang, False

    detected = detect_from_accept_language(request.headers.get("accept-language"))
    return detected, True


def ai_language_instruction(lang: str) -> str:
    code = lang if lang in SUPPORTED_LANGS else DEFAULT_LANG
    instructions = {
        "pt": "Responda sempre em Português natural e claro, mantendo o mesmo idioma do cliente.",
        "en": "Always reply in clear, natural English, matching the customer's language.",
        "es": "Responde siempre en español claro y natural, manteniendo el idioma del cliente.",
    }
    return instructions[code]


TRANSLATIONS: Dict[str, Dict[str, Any]] = {
    "pt": {
        "lang_label": "Idioma",
        "lang_names": {"pt": "Português", "en": "English", "es": "Español"},
        "nav": {
            "home": "Início",
            "config": "Configurar IA",
            "plans": "Planos e Cota",
        },
        "index": {
            "title": "Estúdio de Atendimento, Imagens e Funil de Vendas",
            "subtitle": "Atendimento inteligente para WhatsApp com catálogo visual, simulador e gestão de planos.",
            "cta_config": "Abrir Configuração da IA",
            "cta_plans": "Ver Planos",
        },
        "config": {
            "title": "Configuração Inteligente do Robô",
            "subtitle": "Defina a identidade visual, quando o robô pode mostrar imagens de venda e como ele conduz o cliente pelo funil.",
            "saved_banner": "Configurações salvas com sucesso! O robô e o simulador já estão usando as novas regras.",
            "save_btn": "Salvar Configurações",
            "sim_title": "Testar Atendimento do Robô",
            "sim_subtitle": "Veja como o robô responde e se ele puxa imagem do catálogo.",
            "sim_msg_label": "Mensagem do cliente",
            "sim_btn": "Testar Resposta da IA",
        },
        "plans": {
            "title": "Planos e Cota",
            "subtitle": "Escolha o plano ideal para começar e escalar seu atendimento automatizado.",
            "select_plan": "Selecionar Plano",
            "status_pending": "Aguardando pagamento",
            "status_active": "Ativo",
        },
    },
    "en": {
        "lang_label": "Language",
        "lang_names": {"pt": "Português", "en": "English", "es": "Español"},
        "nav": {
            "home": "Home",
            "config": "Configure AI",
            "plans": "Plans & Quota",
        },
        "index": {
            "title": "Customer Support, Visual Catalog & Sales Funnel Studio",
            "subtitle": "Smart WhatsApp automation with visual catalog, live simulator, and plan management.",
            "cta_config": "Open AI Configuration",
            "cta_plans": "View Plans",
        },
        "config": {
            "title": "Smart Bot Configuration",
            "subtitle": "Set brand identity, when the bot can send sales images, and how it guides leads through the funnel.",
            "saved_banner": "Settings saved successfully! The bot and simulator are now using the updated rules.",
            "save_btn": "Save Settings",
            "sim_title": "Test Bot Response",
            "sim_subtitle": "See how the bot replies and whether it pulls an image from the catalog.",
            "sim_msg_label": "Customer message",
            "sim_btn": "Test AI Response",
        },
        "plans": {
            "title": "Plans & Quota",
            "subtitle": "Choose the right plan to launch and scale your automated customer support.",
            "select_plan": "Select Plan",
            "status_pending": "Pending payment",
            "status_active": "Active",
        },
    },
    "es": {
        "lang_label": "Idioma",
        "lang_names": {"pt": "Português", "en": "English", "es": "Español"},
        "nav": {
            "home": "Inicio",
            "config": "Configurar IA",
            "plans": "Planes y Cuota",
        },
        "index": {
            "title": "Estudio de Atención, Imágenes y Embudo de Ventas",
            "subtitle": "Atención inteligente para WhatsApp con catálogo visual, simulador y gestión de planes.",
            "cta_config": "Abrir Configuración de IA",
            "cta_plans": "Ver Planes",
        },
        "config": {
            "title": "Configuración Inteligente del Bot",
            "subtitle": "Define la identidad visual, cuándo el bot muestra imágenes de venta y cómo guía al cliente en el embudo.",
            "saved_banner": "¡Configuración guardada con éxito! El bot y el simulador ya usan las nuevas reglas.",
            "save_btn": "Guardar Configuración",
            "sim_title": "Probar Respuesta del Bot",
            "sim_subtitle": "Mira cómo responde el bot y si envía una imagen del catálogo.",
            "sim_msg_label": "Mensaje del cliente",
            "sim_btn": "Probar Respuesta de IA",
        },
        "plans": {
            "title": "Planes y Cuota",
            "subtitle": "Elige el plan ideal para empezar y escalar tu atención automatizada.",
            "select_plan": "Elegir Plan",
            "status_pending": "Pendiente de pago",
            "status_active": "Activo",
        },
    },
}


def get_translations(lang: str) -> Dict[str, Any]:
    code = lang if lang in SUPPORTED_LANGS else DEFAULT_LANG
    return TRANSLATIONS[code]