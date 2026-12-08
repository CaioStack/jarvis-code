"""
WhatsApp Listener — escuta notificações do sistema (DBus) e anuncia mensagens recebidas.
Funciona no Linux capturando notificações do WhatsApp Web/Desktop/navegador via org.freedesktop.Notifications.
"""
import json
import re
import threading
import time
from typing import Callable, Optional

# Fila global para mensagens recebidas (consumida pelo main.py via background task)
_whatsapp_queue: "asyncio.Queue" = None
_loop_ref = None

def _get_queue():
    """Lazy init da queue no loop correto."""
    global _whatsapp_queue, _loop_ref
    import asyncio
    try:
        loop = asyncio.get_running_loop()
        if _loop_ref is not loop:
            _whatsapp_queue = asyncio.Queue()
            _loop_ref = loop
    except RuntimeError:
        # Sem loop rodando - será inicializado depois
        pass
    return _whatsapp_queue


def _push_notification(sender: str, preview: str = ""):
    """Adiciona notificação na queue para o main.py anunciar."""
    import asyncio
    q = _get_queue()
    if q:
        try:
            asyncio.run_coroutine_threadsafe(
                q.put({"sender": sender, "preview": preview, "ts": time.time()}),
                _loop_ref
            )
        except Exception as e:
            print(f"[WhatsApp] ⚠️ Falha ao enfileirar notificação: {e}")


# ──────────────────────────────────────────────────────────────────────────────
# DBus Listener Thread
# ──────────────────────────────────────────────────────────────────────────────

_dbus_thread: Optional[threading.Thread] = None
_dbus_running = False
_dbus_session_bus = None

def _extract_sender_from_notification(app_name: str, summary: str, body: str) -> Optional[str]:
    """
    Extrai o nome do remetente da notificação.
    Formatos comuns:
    - summary="Nome do Contato", body="Mensagem..."
    - summary="WhatsApp", body="Nome: Mensagem..."
    """
    s = summary.strip()
    b = body.strip()

    # Caso 1: summary é o nome do contato (padrão WhatsApp Web/Desktop)
    if s and s.lower() not in ("whatsapp", "whatsapp web", "novo mensagem", "new message"):
        # Remove sufixos comuns
        s = re.sub(r'\s*\(.*\)$', '', s)  # remove "(2)" etc
        return s

    # Caso 2: body começa com "Nome: "
    match = re.match(r'^([^:]{1,50}):\s', b)
    if match:
        return match.group(1).strip()

    # Caso 3: tenta extrair do summary mesmo sendo "WhatsApp"
    if s and s.lower() == "whatsapp" and b:
        # Às vezes o nome vem no corpo antes de ":"
        parts = b.split(":", 1)
        if len(parts) > 1 and len(parts[0]) < 40:
            return parts[0].strip()

    return None


def _dbus_listener_thread():
    """Thread que roda o loop DBus e escuta notificações."""
    global _dbus_running

    try:
        import dbus
        from dbus.mainloop.glib import DBusGMainLoop
        from gi.repository import GLib
    except ImportError as e:
        print(f"[WhatsApp] ❌ Dependências DBus não instaladas: {e}")
        print("[WhatsApp] 💡 Instale: pip install pydbus pygobject  OU  sudo apt install python3-dbus python3-gi")
        _dbus_running = False
        return

    DBusGMainLoop(set_as_default=True)

    try:
        bus = dbus.SessionBus()
    except Exception as e:
        print(f"[WhatsApp] ❌ Falha ao conectar no DBus de sessão: {e}")
        _dbus_running = False
        return

    def on_notification(app_name, replaces_id, app_icon, summary, body, actions, hints, expire_timeout):
        """Callback chamado quando uma notificação chega."""
        if not _dbus_running:
            return

        app = str(app_name).lower()
        summ = str(summary)
        bod = str(body)

        # Filtra apenas WhatsApp
        if "whatsapp" not in app and "whatsapp" not in summ.lower():
            return

        sender = _extract_sender_from_notification(app_name, summ, bod)
        if not sender:
            sender = "WhatsApp"  # fallback

        # Limpa preview (remove emojis, limita tamanho)
        preview = bod[:100].strip()
        preview = re.sub(r'[\U0001F300-\U0001FAFF\U00002600-\U000027BF]', '', preview)  # remove emojis básicos

        print(f"[WhatsApp] 🔔 Notificação de: {sender} | Preview: {preview[:50]}")
        _push_notification(sender, preview)

    try:
        # Conecta ao sinal de notificações
        bus.add_match_string("interface='org.freedesktop.Notifications',member='Notify'")
        bus.add_message_filter(on_notification)

        print("[WhatsApp] ✅ Listener DBus iniciado - escutando notificações...")
        _dbus_running = True

        # Loop principal GLib
        loop = GLib.MainLoop()
        loop.run()

    except Exception as e:
        print(f"[WhatsApp] ❌ Erro no listener DBus: {e}")
        _dbus_running = False


def start_listener(log_fn: Callable[[str], None] = print) -> str:
    """Inicia o listener de notificações WhatsApp em background."""
    global _dbus_thread, _dbus_running

    if _dbus_running:
        return "✅ WhatsApp listener já está rodando."

    # Inicializa queue no loop atual
    _get_queue()

    _dbus_thread = threading.Thread(target=_dbus_listener_thread, daemon=True, name="WhatsAppDBusListener")
    _dbus_thread.start()

    # Aguarda um pouco para confirmar que subiu
    time.sleep(0.5)

    if _dbus_running:
        log_fn("SYS: WhatsApp listener ativado - anunciarei novas mensagens.")
        return "🟢 WhatsApp listener iniciado. Anunciarei novas mensagens recebidas."
    else:
        return "❌ Falha ao iniciar WhatsApp listener. Verifique dependências (pydbus, pygobject) e se está rodando em ambiente gráfico com DBus."


def stop_listener(log_fn: Callable[[str], None] = print) -> str:
    """Para o listener de notificações WhatsApp."""
    global _dbus_running

    if not _dbus_running:
        return "ℹ️ WhatsApp listener já está parado."

    _dbus_running = False
    log_fn("SYS: WhatsApp listener desativado.")
    return "🔴 WhatsApp listener parado."


def get_status() -> dict:
    """Retorna status do listener."""
    return {
        "running": _dbus_running,
        "thread_alive": _dbus_thread.is_alive() if _dbus_thread else False,
    }


# ──────────────────────────────────────────────────────────────────────────────
# TOOL Declaration para o LLM
# ──────────────────────────────────────────────────────────────────────────────

TOOL = {
    "name": "whatsapp_listener",
    "description": (
        "Controla o listener de notificações do WhatsApp no Linux (via DBus). "
        "Quando ativo, anuncia automaticamente: 'Mensagem de <nome> no WhatsApp' "
        "sempre que uma notificação do WhatsApp chegar. "
        "Use 'start' para ativar, 'stop' para desativar, 'status' para verificar."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "Ação: 'start' | 'stop' | 'status'",
                "enum": ["start", "stop", "status"]
            }
        },
        "required": ["action"]
    }
}


# ──────────────────────────────────────────────────────────────────────────────
# Entry point chamado pelo action_loader
# ──────────────────────────────────────────────────────────────────────────────

def run(action: str, args: dict, ctx: dict) -> str:
    """Ponto de entrada padrão do action_loader."""
    log_fn = ctx.get("log") or print
    speak_fn = ctx.get("speak")

    act = args.get("action", "status").lower().strip()

    if act == "start":
        result = start_listener(log_fn)
        if speak_fn:
            speak_fn("WhatsApp listener ativado. Anunciarei novas mensagens.")
        return result

    elif act == "stop":
        result = stop_listener(log_fn)
        if speak_fn:
            speak_fn("WhatsApp listener desativado.")
        return result

    elif act == "status":
        status = get_status()
        state = "🟢 Rodando" if status["running"] else "🔴 Parado"
        return f"WhatsApp Listener: {state}"

    else:
        return "Ação inválida. Use: start, stop ou status."